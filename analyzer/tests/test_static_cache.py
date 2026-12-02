from fastapi.testclient import TestClient

from main import create_app
from tests.test_api import FakeStore


def test_web_files_revalidate_every_time(tmp_path):
    # 화면 파일을 고친 뒤 브라우저가 옛 파일을 계속 쓰지 않게, 매번 서버에 바뀌었는지 묻게 한다(바뀌지 않았으면 304)
    (tmp_path / "index.html").write_text("<!doctype html><title>요청 추적기</title>")
    (tmp_path / "styles.css").write_text("body{}")
    with TestClient(create_app(store=FakeStore([]), web_dir=tmp_path)) as c:
        for path in ("/", "/styles.css"):
            assert c.get(path).headers["cache-control"] == "no-cache"
