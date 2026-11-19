import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from core.cutter import calcular_corte_com_rosto
from core.media_tools import MediaToolError, _executar_render_com_fallback, _run, montar_comando_render, obter_opcoes_encoder, renderizar_corte


class MediaToolsTests(unittest.TestCase):
    def test_smart_crop_faz_fallback_no_terco_superior(self):
        class Capture:
            def get(self, propriedade):
                return {3: 1080, 4: 2200, 5: 30}.get(propriedade, 0)

            def set(self, *_):
                return True

            def read(self):
                return True, object()

            def release(self):
                pass

        class Detector:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

            def process(self, *_args):
                return SimpleNamespace(detections=[])

        mediapipe = SimpleNamespace(solutions=SimpleNamespace(face_detection=SimpleNamespace(FaceDetection=lambda **_: Detector())))
        with patch.dict(sys.modules, {'mediapipe': mediapipe}), patch('core.cutter.cv2.VideoCapture', return_value=Capture(), create=True), patch(
            'core.cutter.cv2.cvtColor', return_value=object()
        ):
            filtro = calcular_corte_com_rosto('source.mp4', 0, 4)
        self.assertTrue(filtro.startswith('filter_complex:'))
        self.assertIn('split=2[bgsrc][fgsrc]', filtro)
        self.assertIn('boxblur=10:2,scale=1080:1920[bg]', filtro)
        self.assertIn('[bg][fg]overlay=(W-w)/2:(H-h)/2[outv]', filtro)

    def test_smart_crop_prioriza_maior_face_entre_amostras(self):
        class Capture:
            def get(self, propriedade):
                return {3: 1920, 4: 1080, 5: 30}.get(propriedade, 0)

            def set(self, *_):
                return True

            def read(self):
                return True, object()

            def release(self):
                pass

        class Detection:
            location_data = SimpleNamespace(relative_bounding_box=SimpleNamespace(xmin=0.05, ymin=0.05, width=0.15, height=0.20))

        class Detector:
            def __init__(self):
                self.chamada = 0

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

            def process(self, *_args):
                self.chamada += 1
                if self.chamada == 1:
                    detection = Detection()
                else:
                    detection = SimpleNamespace(location_data=SimpleNamespace(relative_bounding_box=SimpleNamespace(xmin=700 / 1920, ymin=200 / 1080, width=300 / 1920, height=220 / 1080)))
                return SimpleNamespace(detections=[detection])

        mediapipe = SimpleNamespace(solutions=SimpleNamespace(face_detection=SimpleNamespace(FaceDetection=lambda **_: Detector())))
        with patch.dict(sys.modules, {'mediapipe': mediapipe}), patch('core.cutter.cv2.VideoCapture', return_value=Capture(), create=True), patch(
            'core.cutter.cv2.cvtColor', return_value=object()
        ):
            filtro = calcular_corte_com_rosto('source.mp4', 0, 4)
        self.assertTrue(filtro.startswith('crop=608:1080:'))
        self.assertTrue(filtro.endswith(':0'))

    def test_smart_crop_multiplas_faces_distantes_prioriza_face_maior(self):
        class Capture:
            def get(self, propriedade):
                return {3: 1920, 4: 1080, 5: 30}.get(propriedade, 0)

            def set(self, *_):
                return True

            def read(self):
                return True, object()

            def release(self):
                pass

        class Detector:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

            def process(self, *_args):
                faces = [
                    SimpleNamespace(location_data=SimpleNamespace(relative_bounding_box=SimpleNamespace(xmin=0.05, ymin=0.10, width=0.18, height=0.28))),
                    SimpleNamespace(location_data=SimpleNamespace(relative_bounding_box=SimpleNamespace(xmin=0.72, ymin=0.10, width=0.12, height=0.20))),
                ]
                return SimpleNamespace(detections=faces)

        mediapipe = SimpleNamespace(solutions=SimpleNamespace(face_detection=SimpleNamespace(FaceDetection=lambda **_: Detector())))
        with patch.dict(sys.modules, {'mediapipe': mediapipe}), patch('core.cutter.cv2.VideoCapture', return_value=Capture(), create=True), patch(
            'core.cutter.cv2.cvtColor', return_value=object()
        ):
            filtro = calcular_corte_com_rosto('source.mp4', 0, 4)
        self.assertTrue(filtro.startswith('crop=608:1080:'))
        self.assertNotIn('filter_complex:', filtro)

    def test_smart_crop_plano_amplo_usa_fallback_sem_zoom_facial(self):
        class Capture:
            def get(self, propriedade):
                return {3: 1920, 4: 1080, 5: 30}.get(propriedade, 0)

            def set(self, *_):
                return True

            def read(self):
                return True, object()

            def release(self):
                pass

        class Detector:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

            def process(self, *_args):
                face = SimpleNamespace(location_data=SimpleNamespace(relative_bounding_box=SimpleNamespace(xmin=0.4, ymin=0.2, width=0.06, height=0.08)))
                return SimpleNamespace(detections=[face])

        mediapipe = SimpleNamespace(solutions=SimpleNamespace(face_detection=SimpleNamespace(FaceDetection=lambda **_: Detector())))
        with patch.dict(sys.modules, {'mediapipe': mediapipe}), patch('core.cutter.cv2.VideoCapture', return_value=Capture(), create=True), patch(
            'core.cutter.cv2.cvtColor', return_value=object()
        ):
            filtro = calcular_corte_com_rosto('source.mp4', 0, 4)
        self.assertTrue(filtro.startswith('filter_complex:'))
        self.assertIn('boxblur=10:2', filtro)

    def test_smart_crop_active_speaker_prioriza_maior_variacao_labial(self):
        class Capture:
            def get(self, propriedade):
                return {3: 1920, 4: 1080, 5: 30}.get(propriedade, 0)

            def set(self, *_):
                return True

            def read(self):
                return True, object()

            def release(self):
                pass

        def face(x_centro, mar):
            largura, altura = 0.18, 0.30
            pontos = [SimpleNamespace(x=x_centro, y=0.30) for _ in range(468)]
            pontos[0] = SimpleNamespace(x=x_centro - largura / 2, y=0.15)
            pontos[1] = SimpleNamespace(x=x_centro + largura / 2, y=0.45)
            pontos[78] = SimpleNamespace(x=x_centro - largura * 0.10, y=0.32)
            pontos[308] = SimpleNamespace(x=x_centro + largura * 0.10, y=0.32)
            pontos[13] = SimpleNamespace(x=x_centro, y=0.32 - mar * largura * 0.10)
            pontos[14] = SimpleNamespace(x=x_centro, y=0.32 + mar * largura * 0.10)
            return SimpleNamespace(landmark=pontos)

        class Detector:
            def __init__(self):
                self.chamada = 0

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

            def process(self, *_args):
                mar_falante = (0.2, 1.0, 0.3, 1.1, 0.2)[self.chamada]
                self.chamada += 1
                return SimpleNamespace(
                    multi_face_landmarks=[
                        face(0.20, mar_falante),
                        face(0.75, 0.35),
                    ]
                )

        mediapipe = SimpleNamespace(solutions=SimpleNamespace(face_mesh=SimpleNamespace(FaceMesh=lambda **_: Detector())))
        with patch.dict(sys.modules, {'mediapipe': mediapipe}), patch('core.cutter.cv2.VideoCapture', return_value=Capture(), create=True), patch(
            'core.cutter.cv2.cvtColor', return_value=object()
        ):
            filtro = calcular_corte_com_rosto('source.mp4', 0, 4)
        self.assertTrue(filtro.startswith('crop=608:1080:80:'))

    def test_montar_comando_render_usa_parametros_cpu_unificados(self):
        command = montar_comando_render(
            'ffmpeg', 'source.mp4', 'output.mp4', 1.25, 4.75,
            'crop=100:200:10:20,scale=1080:1920:flags=lanczos',
            encoder='libx264',
        )
        self.assertLess(command.index('-i'), command.index('-ss'))
        self.assertLess(command.index('-ss'), command.index('-t'))
        self.assertLess(command.index('-t'), command.index('-avoid_negative_ts'))
        self.assertEqual(command[command.index('-avoid_negative_ts') + 1], 'make_zero')
        self.assertEqual(command[command.index('-t') + 1], '3.500')
        self.assertNotIn('-to', command)
        self.assertIn('crop=100:200:10:20,scale=1080:1920:flags=bicubic,format=yuv420p', command)
        self.assertEqual(command[command.index('-preset') + 1], 'faster')
        self.assertEqual(command[command.index('-crf') + 1], '20')
        self.assertEqual(command[command.index('-b:a') + 1], '160k')

    def test_montar_comando_render_mapeia_saida_do_filtro_complexo(self):
        filtro = (
            'filter_complex:[0:v]split=2[bgsrc][fgsrc];'
            '[bgsrc]scale=540:960:force_original_aspect_ratio=increase,'
            'crop=540:960,boxblur=10:2,scale=1080:1920[bg];'
            '[fgsrc]scale=1080:1920:force_original_aspect_ratio=decrease[fg];'
            '[bg][fg]overlay=(W-w)/2:(H-h)/2[outv]'
        )
        command = montar_comando_render('ffmpeg', 'source.mp4', 'output.mp4', 1, 4, filtro, encoder='libx264')
        self.assertIn('-filter_complex', command)
        self.assertNotIn('-vf', command)
        self.assertEqual(command[command.index('-map') + 1], '[outv]')
        self.assertIn('0:a?', command)

    def test_montar_comando_render_concatena_intervalos_com_zoom(self):
        command = montar_comando_render(
            'ffmpeg', 'source.mp4', 'output.mp4', 1, 4,
            ['crop=100:200:10:20', 'crop=100:200:12:22'],
            encoder='libx264', intervalos=[(1, 3), (5, 8)],
        )
        graph = command[command.index('-filter_complex') + 1]
        self.assertEqual(command.count('-i'), 2)
        self.assertIn('concat=n=2:v=1:a=1', graph)
        self.assertIn('scale=1242:2208', graph)
        self.assertIn('-map', command)
        self.assertIn('[outa]', command)

    def test_montar_comando_render_aplica_fade_com_sobreposicao(self):
        command = montar_comando_render(
            'ffmpeg', 'source.mp4', 'output.mp4', 1, 4,
            ['crop=100:200:10:20', 'crop=100:200:12:22'],
            encoder='libx264', intervalos=[
                {'inicio': 1, 'fim': 3, 'transicao_sugerida': 'fade'},
                {'inicio': 5, 'fim': 8, 'transicao_sugerida': 'fade'},
            ],
        )
        graph = command[command.index('-filter_complex') + 1]
        self.assertIn('xfade=transition=fade:duration=0.500:offset=1.500', graph)
        self.assertIn('acrossfade=d=0.500', graph)
        self.assertNotIn('concat=n=2', graph)

    def test_montar_comando_render_aplica_slide_e_fallback_seco(self):
        slide = montar_comando_render(
            'ffmpeg', 'source.mp4', 'output.mp4', 1, 4, encoder='libx264',
            intervalos=[{'inicio': 1, 'fim': 3, 'transicao_sugerida': 'slide'}, {'inicio': 5, 'fim': 8}],
        )
        slide_graph = slide[slide.index('-filter_complex') + 1]
        self.assertIn('xfade=transition=slideleft', slide_graph)
        self.assertIn('acrossfade=', slide_graph)

        fallback = montar_comando_render(
            'ffmpeg', 'source.mp4', 'output.mp4', 1, 4, encoder='libx264',
            intervalos=[{'inicio': 1, 'fim': 3, 'transicao_sugerida': 'desconhecida'}, {'inicio': 5, 'fim': 8}],
        )
        fallback_graph = fallback[fallback.index('-filter_complex') + 1]
        self.assertIn('concat=n=2', fallback_graph)
        self.assertIn('scale=1242:2208', fallback_graph)

    def test_obter_opcoes_encoder_prioriza_amf_disponivel(self):
        with patch('core.media_tools._encoders_disponiveis', return_value=' h264_amf '):
            options = obter_opcoes_encoder('ffmpeg')
        self.assertEqual(options['name'], 'h264_amf')
        self.assertIn('h264_amf', options['args'])
        self.assertIn('vbr_peak', options['args'])

    def test_render_faz_fallback_para_cpu_em_falha_de_device_amf(self):
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, 'source.mp4')
            output = os.path.join(folder, 'out.mp4')
            open(source, 'wb').close()
            with patch('core.media_tools._encoders_disponiveis', return_value='h264_amf'), patch(
                'core.media_tools._run', side_effect=[MediaToolError('h264_amf: device initialization failed'), None]
            ) as run, patch('core.media_tools.registrar_log'):
                _executar_render_com_fallback('ffmpeg', source, output, 0, 2, 'crop=10:20:0:0', 5)
            self.assertEqual(run.call_count, 2)
            self.assertIn('h264_amf', run.call_args_list[0].args[0])
            self.assertIn('libx264', run.call_args_list[1].args[0])

    def test_run_rejects_nonzero_returncode(self):
        with patch('core.media_tools.subprocess.run', return_value=type('Result', (), {'returncode': 1, 'stderr': 'ffmpeg failed', 'stdout': ''})()):
            with self.assertRaises(MediaToolError):
                _run(['ffmpeg'], 5)

    def test_run_converts_timeout_to_media_error(self):
        import subprocess
        with patch('core.media_tools.subprocess.run', side_effect=subprocess.TimeoutExpired(['ffmpeg'], 5)):
            with self.assertRaises(MediaToolError):
                _run(['ffmpeg'], 5)

    def test_render_rejects_missing_source_before_process(self):
        with self.assertRaises(MediaToolError):
            renderizar_corte('missing.mp4', 'out.mp4', 0, 2)

    def test_render_removes_invalid_partial_output(self):
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, 'source.mp4')
            output = os.path.join(folder, 'out.mp4')
            open(source, 'wb').close()
            with patch('core.media_tools.obter_duracao', return_value=10), patch('core.media_tools.localizar_ferramentas', return_value=('ffmpeg', 'ffprobe')), patch('core.media_tools._run', side_effect=MediaToolError('timeout')):
                with self.assertRaises(MediaToolError):
                    renderizar_corte(source, output, 0, 2)
            self.assertFalse(os.path.exists(output))

    def test_render_rejects_successful_ffmpeg_without_output_file(self):
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, 'source.mp4')
            output = os.path.join(folder, 'out.mp4')
            open(source, 'wb').close()
            with patch('core.media_tools.obter_duracao', return_value=10), patch('core.media_tools.localizar_ferramentas', return_value=('ffmpeg', 'ffprobe')), patch('core.media_tools._run'):
                with self.assertRaises(MediaToolError):
                    renderizar_corte(source, output, 0, 2)


if __name__ == '__main__':
    unittest.main()
