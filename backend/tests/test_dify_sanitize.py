from app.dify.sanitize import clean_outputs, extract_file_links, map_files, rewrite_file_links

O = "http://dify.example"
URL = f"{O}/files/tools/cb9b3aaa-9f1a-4939-996c-beebf5bfc60c.png?timestamp=1&nonce=0&sign=x"


def test_rewrite_and_extract_file_links():
    md = f"图：\n![a.png]({URL})\n外链 http://other.example/files/tools/x.png 不动"
    out = rewrite_file_links(md, O, "c1", "m1")
    assert "![a.png](/api/agent/files/c1/m1/cb9b3aaa-9f1a-4939-996c-beebf5bfc60c)" in out
    assert "dify.example" not in out and "http://other.example/files/tools/x.png" in out
    assert extract_file_links(md, O) == {"cb9b3aaa-9f1a-4939-996c-beebf5bfc60c": URL}


def test_clean_outputs_redacts_keys_and_header_lines():
    out = clean_outputs({"api_key": "s1", "access_token": "s2", "keyword": "流感", "total_tokens": 9,
                         "headers": {"x-api-key": "s3", "content-type": "a/b"},
                         "raw": "POST /q HTTP/1.1\r\nX-API-Key: abc123\r\nAuthorization: Bearer zzz\r\n"}, O, "c", "m")
    assert out["api_key"] == out["access_token"] == "***"
    assert out["keyword"] == "流感" and out["total_tokens"] == "9"
    assert '"x-api-key": "***"' in out["headers"] and "a/b" in out["headers"]
    assert "abc123" not in out["raw"] and "zzz" not in out["raw"]


def test_clean_outputs_drops_usage_and_empty_truncates_long():
    out = clean_outputs({"usage": {"total_tokens": 1}, "reasoning_content": "", "text": "字" * 4100}, O, "c", "m")
    assert set(out) == {"text"}
    assert out["text"].endswith("…（已截断）") and len(out["text"]) == 4000 + len("…（已截断）")


def test_clean_outputs_rewrites_links_inside_values():
    assert "/api/agent/files/c/m/" in clean_outputs({"answer": f"![x]({URL})"}, O, "c", "m")["answer"]


def test_map_files_stream_and_history_shapes():
    s = map_files([{"related_id": "f1", "filename": "a.docx", "type": "document", "mime_type": "x", "size": 5, "url": URL}], "c", "m")
    h = map_files([{"upload_file_id": "f1", "filename": "a.docx", "type": "document", "mime_type": "x", "size": 5, "url": URL}], "c", "m")
    assert s == h == [{"id": "f1", "filename": "a.docx", "type": "document", "mime_type": "x", "size": 5, "url": "/api/agent/files/c/m/f1"}]


def test_header_redaction_nested_list_and_inline():
    raw = "POST /q HTTP/1.1\r\nHost: h\r\nX-API-Key: abc123secret\r\n"
    for outs in ({"result": {"request": raw}}, {"output": [raw]}, {"cmd": 'curl -H "X-API-Key: abc123secret" http://h'}):
        out = clean_outputs(outs, O, "c", "m")
        text = "".join(out.values())
        assert "abc123secret" not in text and "***" in text


def test_key_name_plurals_and_acronyms():
    out = clean_outputs({"api_keys": "a", "secrets": "b", "passwords": "c", "XAPIKey": "d", "XAPIKEY": "e",
                         "keyword": "k", "total_tokens": 9}, O, "c", "m")
    for k in ("api_keys", "secrets", "passwords", "XAPIKey", "XAPIKEY"):
        assert out[k] == "***"
    assert out["keyword"] == "k" and out["total_tokens"] == "9"


def test_link_regex_does_not_swallow_following_text():
    assert rewrite_file_links(f"链接：{URL}。下一句 结束", O, "c", "m").endswith("。下一句 结束")
    assert extract_file_links(f"链接：{URL}。下一句", O) == {"cb9b3aaa-9f1a-4939-996c-beebf5bfc60c": URL}
    out = clean_outputs({"o": {"t": f"见 {URL}\n下一行内容"}}, O, "c", "m")
    assert "下一行内容" in out["o"]
