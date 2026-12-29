import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

function applyPixelArtTexture(tex) {
  if (!tex) return;
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.NearestFilter;
  tex.generateMipmaps = false;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
}

export class PzCharViewer {
  constructor(container, options = {}) {
    this.container = container;
    this.onPlaybackTick = typeof options.onPlaybackTick === 'function' ? options.onPlaybackTick : null;
    this.onClipsLoaded = typeof options.onClipsLoaded === 'function' ? options.onClipsLoaded : null;
    this.onError = typeof options.onError === 'function' ? options.onError : null;

    this.disposed = false;
    this.modelRoot = null;
    this.modelPivot = new THREE.Group();
    this.modelYawDeg = 0;
    this.bodyMat = null;
    this.hairMat = null;
    this.beardMat = null;
    this.currentSkinTex = null;

    this.loader = new GLTFLoader();
    this.texLoader = new THREE.TextureLoader();
    this.mixer = null;
    this.clips = [];
    this.activeAction = null;
    this.activeClipName = '';
    this.playing = true;
    this.speed = 1.0;
    this.clock = new THREE.Clock();
    this.rafId = 0;
    this._tickAccum = 0;
    this._loadToken = 0;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color('#0d1520');

    const w = container.clientWidth > 0 ? container.clientWidth : 360;
    const h = container.clientHeight > 0 ? container.clientHeight : 480;

    this.camera = new THREE.PerspectiveCamera(36, w / h, 0.05, 50);
    this.camera.position.set(1.25, 1.32, 3.25);

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'default' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.08;
    this.renderer.domElement.className = 'vf-char-3d-canvas';
    container.replaceChildren(this.renderer.domElement);
    window.requestAnimationFrame(() => this._handleResize());

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.enablePan = true;
    this.controls.minDistance = 0.65;
    this.controls.maxDistance = 6.5;
    this.controls.target.set(0, 0.92, 0);
    this.controls.maxPolarAngle = Math.PI * 0.56;
    this.controls.update();

    this._setupLightsAndStage();
    this.scene.add(this.modelPivot);

    this._resizeObserver = new ResizeObserver(() => this._handleResize());
    this._resizeObserver.observe(container);

    this._animate();
  }

  _setupLightsAndStage() {
    const hemi = new THREE.HemisphereLight(0xcde2ff, 0x202630, 0.95);
    this.scene.add(hemi);

    const key = new THREE.DirectionalLight(0xfff1dc, 1.85);
    key.position.set(2.4, 3.4, 3.0);
    this.scene.add(key);

    const fill = new THREE.DirectionalLight(0x9bc4ff, 0.65);
    fill.position.set(-2.6, 1.8, 1.8);
    this.scene.add(fill);

    const rim = new THREE.DirectionalLight(0x88bfff, 1.25);
    rim.position.set(-1.8, 2.8, -2.8);
    this.scene.add(rim);

    const floorGeo = new THREE.CylinderGeometry(1.35, 1.35, 0.03, 48);
    const floorMat = new THREE.MeshStandardMaterial({
      color: 0x16202e,
      roughness: 0.9,
      metalness: 0.05,
    });
    const floor = new THREE.Mesh(floorGeo, floorMat);
    floor.position.y = -0.015;
    this.scene.add(floor);

    this.gridHelper = new THREE.GridHelper(4.0, 12, 0x3b4e68, 0x1f2b3d);
    this.gridHelper.position.y = 0.002;
    this.gridHelper.visible = true;
    this.scene.add(this.gridHelper);

    this.axesHelper = new THREE.AxesHelper(0.95);
    this.axesHelper.position.set(0, 0.008, 0);
    this.axesHelper.visible = true;
    this.scene.add(this.axesHelper);
  }

  _handleResize() {
    if (this.disposed || !this.container) return;
    const w = Math.max(120, this.container.clientWidth || 360);
    const h = Math.max(160, this.container.clientHeight || 420);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  _animate() {
    if (this.disposed) return;
    this.rafId = window.requestAnimationFrame(() => this._animate());
    const dt = Math.min(this.clock.getDelta(), 0.1);
    if (this.mixer && this.playing) {
      this.mixer.update(dt * this.speed);
      this._tickAccum += dt;
      if (this.onPlaybackTick && this._tickAccum >= 0.06) {
        this._tickAccum = 0;
        this.onPlaybackTick(this.getPlaybackState());
      }
    }
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  _clearCurrentModel() {
    if (this.mixer) {
      this.mixer.stopAllAction();
      this.mixer = null;
    }
    this.activeAction = null;
    this.clips = [];
    if (this.modelRoot) {
      this.modelPivot.remove(this.modelRoot);
      this.modelRoot.traverse((node) => {
        if (node.isMesh) {
          if (node.geometry) node.geometry.dispose();
          const mats = Array.isArray(node.material) ? node.material : [node.material];
          mats.forEach((m) => {
            if (!m) return;
            if (m.map && m.map !== this.currentSkinTex) m.map.dispose();
            m.dispose();
          });
        }
      });
      this.modelRoot = null;
    }
    this.bodyMat = null;
    this.hairMat = null;
    this.beardMat = null;
  }

  async loadGlb(glbUrl, opts = {}) {
    if (this.disposed) return;
    const token = ++this._loadToken;
    const gltf = await new Promise((resolve, reject) => {
      this.loader.load(glbUrl, resolve, undefined, (err) => {
        console.error('[PZ Viewer] Erro ao carregar GLB:', err);
        reject(err instanceof Error ? err : new Error(String(err || 'Falha ao carregar GLB')));
      });
    });
    if (this.disposed || token !== this._loadToken) return;

    this._clearCurrentModel();
    const root = gltf.scene;
    root.updateMatrixWorld(true);

    // Gira 180° se necessário: no rig PZ convertido via C=(x,-z,y) e export_yup, frente fica em -Z -> gira PI para +Z
    root.rotation.y = Math.PI;
    root.updateMatrixWorld(true);

    const box = new THREE.Box3().setFromObject(root);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);

    const h = Math.max(0.01, size.y || 1.0);
    const scale = 1.8 / h;
    root.scale.setScalar(scale);
    root.position.set(-center.x * scale, -box.min.y * scale, -center.z * scale);

    root.traverse((node) => {
      if (!node.isMesh) return;
      node.frustumCulled = false;
      const mats = Array.isArray(node.material) ? node.material : [node.material];
      mats.forEach((mat) => {
        if (!mat) return;
        const mName = String(mat.name || '').toLowerCase();
        if (mat.map) applyPixelArtTexture(mat.map);
        if (mName.includes('pz_body_mat')) {
          this.bodyMat = mat;
        } else if (mName.includes('pz_hair_mat')) {
          this.hairMat = mat;
          mat.alphaTest = 0.25;
          mat.side = THREE.DoubleSide;
        } else if (mName.includes('pz_beard_mat')) {
          this.beardMat = mat;
          mat.alphaTest = 0.25;
          mat.side = THREE.DoubleSide;
        }
        mat.needsUpdate = true;
      });
    });

    this.modelRoot = root;
    this.modelPivot.rotation.y = THREE.MathUtils.degToRad(this.modelYawDeg);
    this.modelPivot.add(root);

    if (opts.hairHex) this.setHairColor(opts.hairHex);
    if (opts.beardHex) this.setBeardColor(opts.beardHex);
    if (opts.skinUrl) {
      await this.setSkinTexture(opts.skinUrl);
    }

    this.clips = Array.isArray(gltf.animations) ? gltf.animations : [];
    if (this.clips.length) {
      this.mixer = new THREE.AnimationMixer(root);
      const wanted = opts.animationName || this.activeClipName || this.clips[0].name;
      this.setAnimation(wanted);
    } else {
      this.activeClipName = '';
    }

    if (this.onClipsLoaded) {
      this.onClipsLoaded(this.clips.map((c) => c.name));
    }
  }

  async setSkinTexture(skinUrl) {
    if (this.disposed || !skinUrl) return;
    const tex = await new Promise((resolve, reject) => {
      this.texLoader.load(skinUrl, resolve, undefined, reject);
    });
    if (this.disposed) {
      tex.dispose();
      return;
    }
    tex.flipY = false;
    applyPixelArtTexture(tex);
    if (this.bodyMat) {
      if (this.currentSkinTex && this.currentSkinTex !== tex) {
        this.currentSkinTex.dispose();
      }
      this.currentSkinTex = tex;
      this.bodyMat.map = tex;
      this.bodyMat.needsUpdate = true;
    } else {
      tex.dispose();
    }
  }

  setHairColor(hex) {
    if (this.hairMat && hex) {
      this.hairMat.color.set(hex);
      this.hairMat.needsUpdate = true;
    }
  }

  setBeardColor(hex) {
    if (this.beardMat && hex) {
      this.beardMat.color.set(hex);
      this.beardMat.needsUpdate = true;
    }
  }

  setAnimation(name) {
    if (!this.mixer || !this.clips.length) return;
    const clip = this.clips.find((c) => c.name === name) || this.clips[0];
    if (!clip) return;
    const nextAction = this.mixer.clipAction(clip);
    nextAction.reset();
    nextAction.setLoop(THREE.LoopRepeat, Infinity);
    nextAction.play();
    if (this.activeAction && this.activeAction !== nextAction) {
      this.activeAction.stop();
    }
    this.activeAction = nextAction;
    this.activeClipName = clip.name;
    this.mixer.setTime(0);
    if (this.onPlaybackTick) this.onPlaybackTick(this.getPlaybackState());
  }

  setPlaying(isPlaying) {
    this.playing = Boolean(isPlaying);
    this.clock.getDelta();
  }

  setSpeed(rate) {
    const num = Number(rate);
    if (Number.isFinite(num) && num >= 0.1 && num <= 4.0) {
      this.speed = num;
    }
  }

  seekNormalized(t) {
    if (!this.mixer || !this.activeAction) return;
    const clip = this.activeAction.getClip();
    const dur = Math.max(0.001, clip.duration || 1);
    const clamped = Math.max(0, Math.min(1, Number(t) || 0));
    this.activeAction.time = clamped * dur;
    this.mixer.update(0);
  }

  getPlaybackState() {
    if (!this.activeAction) {
      return { name: '', time: 0, duration: 1, norm: 0, playing: this.playing };
    }
    const clip = this.activeAction.getClip();
    const dur = Math.max(0.001, clip.duration || 1);
    const cur = ((this.activeAction.time % dur) + dur) % dur;
    return {
      name: this.activeClipName,
      time: cur,
      duration: dur,
      norm: cur / dur,
      playing: this.playing,
    };
  }

  setShowGuides(show) {
    const vis = Boolean(show);
    if (this.gridHelper) this.gridHelper.visible = vis;
    if (this.axesHelper) this.axesHelper.visible = vis;
  }

  setModelYawDeg(deg) {
    this.modelYawDeg = Number(deg) || 0;
    this.modelPivot.rotation.y = THREE.MathUtils.degToRad(this.modelYawDeg);
  }

  setCameraPreset(preset) {
    const p = String(preset || 'full');
    if (p === 'face') {
      this.camera.position.set(0.35, 1.56, 1.05);
      this.controls.target.set(0, 1.52, 0);
    } else if (p === 'back') {
      this.camera.position.set(-0.95, 1.32, -2.55);
      this.controls.target.set(0, 1.0, 0);
    } else {
      // 'full' ou 'reset'
      this.camera.position.set(1.25, 1.32, 3.25);
      this.controls.target.set(0, 0.92, 0);
    }
    this.controls.update();
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    if (this.rafId) window.cancelAnimationFrame(this.rafId);
    if (this._resizeObserver) this._resizeObserver.disconnect();
    this._clearCurrentModel();
    if (this.currentSkinTex) {
      this.currentSkinTex.dispose();
      this.currentSkinTex = null;
    }
    this.controls.dispose();
    this.renderer.dispose();
    if (this.container) this.container.replaceChildren();
  }
}

window.PzCharViewer = PzCharViewer;
