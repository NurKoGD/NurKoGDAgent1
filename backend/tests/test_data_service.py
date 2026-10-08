"""T8 的验收测试 —— 数据服务。"""
import pandas as pd
import pytest

from backend.data_service import extract_schema, load_dataframe, save_upload


@pytest.fixture
def csv_path(tmp_path):
    p = tmp_path / "t.csv"
    pd.DataFrame({"a": [1, 2, None], "b": ["x", "y", "z"]}).to_csv(p, index=False)
    return p


def test_load_csv(csv_path):
    df = load_dataframe(csv_path)
    assert list(df.columns) == ["a", "b"]
    assert len(df) == 3


def test_load_unsupported_extension_raises(tmp_path):
    p = tmp_path / "t.txt"
    p.write_text("hi", encoding="utf-8")
    with pytest.raises(ValueError, match="不支持"):
        load_dataframe(p)


def test_extract_schema(csv_path):
    schema = extract_schema(load_dataframe(csv_path))
    assert schema["row_count"] == 3
    assert schema["columns"] == ["a", "b"]
    assert schema["missing"]["a"] == 1
    assert len(schema["head"]) == 3


def test_extract_schema_keeps_a_scrollable_preview_sample_of_up_to_50_rows(tmp_path):
    path = tmp_path / "large.csv"
    pd.DataFrame({"a": range(60), "b": [f"row-{i}" for i in range(60)]}).to_csv(path, index=False)

    schema = extract_schema(load_dataframe(path))

    assert schema["row_count"] == 60
    assert len(schema["head"]) == 50
    assert schema["head"][0]["a"] == 0
    assert schema["head"][-1]["a"] == 49


def test_save_upload_writes_file(tmp_path):
    path = save_upload(b"a,b\n1,2\n", "my data.csv", str(tmp_path))
    assert path.exists()
    assert pd.read_csv(path).shape == (1, 2)


def test_save_upload_sanitizes_filename(tmp_path):
    """路径穿越防护：文件名里的目录成分必须被剥掉。"""
    path = save_upload(b"a\n1\n", "../../evil.csv", str(tmp_path))
    assert path.parent == tmp_path
    assert ".." not in path.name
