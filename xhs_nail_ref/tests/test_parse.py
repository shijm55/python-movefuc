from nailref.parse import (detail_from_raw, extract_initial_state, find_note_refs, image_token, parse_count,
                           raw_note_from_state, ref_from_href, sniff_image_ext)

NID = "6650f0c2000000001e0219ab"


def test_parse_count():
    assert parse_count("1.2万") == 12000
    assert parse_count("10万+") == 100000
    assert parse_count("1,234") == 1234
    assert parse_count("赞") == 0
    assert parse_count("") == 0
    assert parse_count(None) == 0
    assert parse_count(37) == 37
    assert parse_count("3k") == 3000


def test_ref_from_href():
    r = ref_from_href(f"/search_result/{NID}?xsec_token=ABC%3D&xsec_source=pc_search")
    assert r.note_id == NID and r.xsec_token == "ABC=" and r.xsec_source == "pc_search"
    r = ref_from_href(f"/user/profile/5f00aa/{NID}?xsec_token=T")
    assert r.note_id == NID and r.xsec_token == "T"
    r = ref_from_href(f"https://www.xiaohongshu.com/explore/{NID}")
    assert r.note_id == NID and r.xsec_token == ""
    assert ref_from_href("/user/profile/5f00aa") is None
    assert ref_from_href("/explore") is None


def test_find_note_refs_search_and_board_shapes():
    search = {"data": {"items": [
        {"id": NID, "model_type": "note", "xsec_token": "t1",
         "note_card": {"type": "normal", "display_title": "猫眼", "interact_info": {"liked_count": "1.5万"}}},
        {"id": "a" * 24, "model_type": "note", "xsec_token": "t2",
         "note_card": {"type": "video", "interact_info": {"liked_count": "88"}}},
        {"id": "b" * 24, "model_type": "hot_query", "xsec_token": "t3"},
    ]}}
    refs = find_note_refs(search)
    assert [r.note_id for r in refs] == [NID, "a" * 24]
    assert refs[0].liked == 15000 and refs[0].title == "猫眼" and not refs[0].is_video
    assert refs[1].is_video

    board = {"data": {"notes": [{"note_id": NID, "xsec_token": "x", "display_title": "法式",
                                 "interact_info": {"liked_count": "230"}, "type": "normal"}]}}
    refs = find_note_refs(board)
    assert refs[0].liked == 230 and refs[0].title == "法式"


def _html(state_js: str) -> str:
    return f"<html><script>window.__INITIAL_STATE__={state_js}</script></html>"


def test_extract_detail():
    state = ('{"user":{"loggedIn":true},"note":{"currentNoteId":"%s","noteDetailMap":{"%s":{"comments":undefined,'
             '"note":{"noteId":"%s","type":"normal","title":"秋冬显白","desc":"奶咖色 #美甲[话题]#",'
             '"time":1730000000000,"user":{"nickname":"小美","userId":"u1"},'
             '"interactInfo":{"likedCount":"2.3万","collectedCount":"1万","commentCount":"120"},'
             '"tagList":[{"name":"美甲"},{"name":"秋冬美甲"}],'
             '"imageList":[{"urlDefault":"http://sns-webpic-qc.xhscdn.com/202411/abcd/1040g2/spectrum/xyz!nd_dft_wlteh_webp_3",'
             '"width":1080,"height":1440,"infoList":[{"imageScene":"WB_PRV","url":"http://p/1"},{"imageScene":"WB_DFT","url":"http://d/1"}]}]}}}}}'
             ) % (NID, NID, NID)
    raw = raw_note_from_state(extract_initial_state(_html(state)), NID)
    d = detail_from_raw(raw, prefer_original=True)
    assert d.note_id == NID and d.title == "秋冬显白" and d.author == "小美"
    assert d.liked == 23000 and d.collected == 10000 and d.comments == 120
    assert d.tags == ["美甲", "秋冬美甲"]
    assert d.published_at.year == 2024
    assert d.images[0][0] == "https://sns-img-bd.xhscdn.com/1040g2/spectrum/xyz"
    assert d.images[0][1].startswith("https://sns-webpic-qc.xhscdn.com/")
    assert "https://d/1" in d.images[0] and "https://p/1" in d.images[0]
    # 不知道 ID 时（短链接），唯一一条也能取到
    assert raw_note_from_state(extract_initial_state(_html(state)), None)["noteId"] == NID


def test_extract_detail_missing():
    assert extract_initial_state("<html></html>") is None
    assert raw_note_from_state(extract_initial_state(_html('{"note":{"noteDetailMap":{}}}')), NID) is None


def test_image_token_and_sniff():
    assert image_token("http://h/2024/abc/110/0/01e5_0.jpg!nd_dft") == "110/0/01e5_0.jpg"
    assert image_token("http://h/a") is None
    assert sniff_image_ext(b"\xff\xd8\xff\xe0....") == "jpg"
    assert sniff_image_ext(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "webp"
    assert sniff_image_ext(b"\x00\x00\x00\x1cftypavif") == "avif"
