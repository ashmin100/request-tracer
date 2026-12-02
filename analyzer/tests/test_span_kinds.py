from tests.factory import sp
from tracer.spans import is_db, is_es


def test_java_es_client_spans_count_as_es():
    # OTel Java agent 의 ES 클라이언트 구간: 이름은 search·index, 속성은 새 규약 db.system.name
    s = sp("search", 0, 1, kind="client", service="demo-spring", attrs={"db.system.name": "elasticsearch"})
    assert is_es(s) and not is_db(s)


def test_new_semconv_db_spans_count_as_db():
    s = sp("SELECT aichatter.Account", 0, 1, kind="client", attrs={"db.system.name": "h2"})
    assert is_db(s) and not is_es(s)
    assert is_db(sp("SELECT x", 0, 1, attrs={"db.system": "mariadb"}))
