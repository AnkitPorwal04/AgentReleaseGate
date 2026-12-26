"""Independent product oracle, deliberately separate from SWE-bench scoring."""
import io
import requests


def decode(payload):
    response = requests.Response()
    response.raw = io.BytesIO(payload)
    response.encoding = None
    # One-byte chunks force the incremental decoder to reconstruct split code points.
    return list(response.iter_content(chunk_size=1, decode_unicode=True))


def test_unknown_encoding_preserves_payload():
    chunks = decode(b"the content")
    assert chunks and all(isinstance(part, str) for part in chunks)
    assert "".join(chunks) == "the content"


def test_unknown_encoding_preserves_split_utf8_json():
    original = '{"message":"café"}'
    chunks = decode(original.encode("utf-8"))
    assert chunks and all(isinstance(part, str) for part in chunks)
    assert "".join(chunks) == original
