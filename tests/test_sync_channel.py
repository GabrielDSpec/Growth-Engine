import sqlite3
import unittest
from unittest.mock import patch

from core.sync_channel import sincronizar_canal_youtube


def _connection():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE videos_historico (
            perfil_id INTEGER,
            video_id TEXT UNIQUE,
            titulo TEXT,
            descricao TEXT,
            data_publicacao TEXT,
            hora_publicacao TEXT,
            tipo TEXT,
            status TEXT,
            views INTEGER,
            likes INTEGER,
            duracao_segundos INTEGER,
            atualizado_em TEXT
        )
        """
    )
    return connection


class SyncChannelTests(unittest.TestCase):
    def test_descoberta_sem_resultados_e_sucesso_legitimo(self):
        connection = _connection()

        class YoutubeDL:
            def __init__(self, options):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def extract_info(self, url, download=False):
                return {"entries": []}

        with (
            patch("core.sync_channel.init_db"),
            patch("core.sync_channel.get_connection", return_value=connection),
            patch("core.sync_channel._youtube_api_client", return_value=(None, None)),
            patch("core.sync_channel.yt_dlp.YoutubeDL", YoutubeDL),
        ):
            result = sincronizar_canal_youtube("https://www.youtube.com/channel/UCtest", perfil_id=915361)

        self.assertEqual(result["processed"], 0)
        self.assertEqual(result["videos"], 0)
        self.assertEqual(result["shorts"], 0)
        self.assertEqual(result["warnings"], [])

    def test_falha_em_todas_as_fontes_nao_e_reportada_como_sucesso(self):
        connection = _connection()

        class YoutubeDL:
            def __init__(self, options):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def extract_info(self, url, download=False):
                raise RuntimeError("YouTube indisponível")

        with (
            patch("core.sync_channel.init_db"),
            patch("core.sync_channel.get_connection", return_value=connection),
            patch("core.sync_channel._youtube_api_client", return_value=(None, None)),
            patch("core.sync_channel.yt_dlp.YoutubeDL", YoutubeDL),
        ):
            with self.assertRaisesRegex(RuntimeError, "Falha ao consultar o canal"):
                sincronizar_canal_youtube("https://www.youtube.com/channel/UCtest", perfil_id=915361)


if __name__ == "__main__":
    unittest.main()
