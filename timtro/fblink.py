"""Chuẩn hóa & kiểm tra link bài đăng Facebook.

Lỗi cũ: trang tìm kiếm Facebook chứa nhiều thẻ <a> có chữ "/posts/" (vd. tab "Bài viết" = /search/posts/?q=...).
Bộ cào lấy nhầm thẻ đó làm link bài, rồi clean_link() cắt "?q=..." và thêm "/" -> "https://www.facebook.com/search/posts//".
Module này chỉ chấp nhận link THẬT của một bài viết/bình luận; mọi link khác bị loại và có phương án dự phòng rõ ràng.
"""
import re
import urllib.parse

FB = "https://www.facebook.com"
_ID = r"[A-Za-z0-9_-]{6,}"          # id số (1234567890) hoặc dạng mới pfbid0abc...
_HOST = re.compile(r"(?:^|\.)facebook\.com$", re.I)
_BAD_FIRST = re.compile(r"^/(search|hashtag|watch|marketplace|events|help|policies|login|ads|business|gaming|reel)(/|$)", re.I)
_GROUP_POST = re.compile(rf"^/groups/([^/]+)/(posts|permalink)/({_ID})", re.I)
_USER_POST = re.compile(rf"^/([^/]+)/posts/({_ID})", re.I)
_SHARE = re.compile(r"^/share/([pv])/([A-Za-z0-9_-]+)", re.I)
_GROUP = re.compile(r"^/groups/([^/?#]+)", re.I)
_RESERVED_GROUP = {"feed", "discover", "joins", "create", "notifications", "search", "requests"}


def _split(url):
    try:
        p = urllib.parse.urlsplit((url or "").strip())
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or not _HOST.search(p.hostname or ""):
        return None
    return p


def clean_link(url):
    """Trả về link bài/bình luận đã chuẩn hóa, hoặc "" nếu `url` KHÔNG phải link bài viết thật."""
    p = _split(url)
    if not p:
        return ""
    q = urllib.parse.parse_qs(p.query)
    cid = (q.get("comment_id") or [""])[0]
    cid = cid if cid.isdigit() else ""
    rid = (q.get("reply_comment_id") or [""])[0]
    rid = rid if rid.isdigit() else ""
    if rid and not cid:
        cid, rid = rid, ""
    extra = (f"comment_id={cid}" if cid else "") + (f"&reply_comment_id={rid}" if cid and rid else "")
    path = re.sub(r"/{2,}", "/", p.path or "/")
    if path in ("/permalink.php", "/story.php"):
        sid = (q.get("story_fbid") or [""])[0]
        if not sid:
            return ""
        base = f"{FB}{path}?story_fbid={urllib.parse.quote(sid)}"
        if (q.get("id") or [""])[0]:
            base += "&id=" + urllib.parse.quote(q["id"][0])
        return base + (f"&{extra}" if extra else "")
    if _BAD_FIRST.match(path):
        return ""
    m = _GROUP_POST.match(path)
    if m:
        base = f"{FB}/groups/{m.group(1)}/{m.group(2).lower()}/{m.group(3)}/"
    else:
        m = _SHARE.match(path)
        if m:
            base = f"{FB}/share/{m.group(1).lower()}/{m.group(2)}/"
        else:
            m = _USER_POST.match(path)
            if not m or m.group(1).lower() in ("groups", "search", "hashtag"):
                return ""
            base = f"{FB}/{m.group(1)}/posts/{m.group(2)}/"
    return base + (f"?{extra}" if extra else "")


def comment_link(plink, raw):
    """Link bình luận chính xác = link bài + comment_id lấy từ link thô của bình luận (kể cả khi link thô trỏ sang trang ảnh...)."""
    base = clean_link(plink)
    if not base or "comment_id=" in base:
        return base if "comment_id=" in base else ""
    p = _split(raw)
    if not p:
        return ""
    q = urllib.parse.parse_qs(p.query)
    cid = (q.get("comment_id") or [""])[0]
    rid = (q.get("reply_comment_id") or [""])[0]
    if not cid.isdigit():
        return ""
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}comment_id={cid}" + (f"&reply_comment_id={rid}" if rid.isdigit() else "")


def from_photo(href, gid=""):
    """Link ảnh trong bài (bấm vào ảnh) -> link bài nhóm nếu suy ra được (set=gm.<id bài>), không thì link ảnh. "" nếu không hợp lệ."""
    p = _split(href)
    if not p:
        return ""
    path = re.sub(r"/{2,}", "/", p.path or "/")
    if not (re.match(r"^/photo(\.php)?/?$", path) or "/photos/" in path):
        return ""
    q = urllib.parse.parse_qs(p.query)
    st = (q.get("set") or [""])[0]
    m = re.match(r"^(?:gm|pcb)\.(\d{6,})", st)
    if m and gid:
        return f"{FB}/groups/{gid}/posts/{m.group(1)}/"
    fbid = (q.get("fbid") or [""])[0]
    if fbid.isdigit():
        return f"{FB}/photo/?fbid={fbid}" + (f"&set={urllib.parse.quote(st)}" if st else "")
    return ""


def clean_photo(url):
    p = _split(url)
    if not p or not re.match(r"^/photo/?$", p.path or ""):
        return ""
    fbid = (urllib.parse.parse_qs(p.query).get("fbid") or [""])[0]
    return f"{FB}/photo/?fbid={fbid}" if fbid.isdigit() else ""


def is_post_url(url):
    return bool(clean_link(url))


def post_id(url):
    """Id bài viết (số hoặc pfbid) từ link; "" nếu không có."""
    p = _split(url)
    if not p:
        return ""
    q = urllib.parse.parse_qs(p.query)
    if (q.get("story_fbid") or [""])[0]:
        return q["story_fbid"][0]
    for rx, g in ((_GROUP_POST, 3), (_USER_POST, 2), (_SHARE, 2)):
        m = rx.match(re.sub(r"/{2,}", "/", p.path or "/"))
        if m:
            return m.group(g)
    return ""


def group_id(url):
    p = _split(url)
    m = _GROUP.match(p.path) if p else None
    return m.group(1) if m and m.group(1).lower() not in _RESERVED_GROUP else ""


def resolve(row):
    """Link CHÍNH XÁC để hiển thị cho 1 tin. Trả về (url, loại):
    'post' | 'comment' | 'post_of_comment' (bình luận nhưng chỉ lấy được link bài chứa nó) | 'web' | '' (chưa lấy được).
    Không còn link tìm kiếm / link nhóm làm dự phòng."""
    url = (row.get("link") or "").strip()
    if (row.get("nguon") or "Facebook") != "Facebook":
        return (url, "web") if re.match(r"^https?://", url, re.I) else ("", "")
    good = clean_link(url)
    if not good:
        ph = clean_photo(url)
        return (ph, "photo") if ph else ("", "")
    if "comment_id=" in good:
        return good, "comment"
    return good, ("post_of_comment" if row.get("loai") == "Comment" else "post")


LABELS = {"post": "Mở bài gốc trên Facebook", "comment": "Mở đúng bình luận trên Facebook",
          "post_of_comment": "Mở bài chứa bình luận này", "photo": "Mở ảnh của bài (xem bài từ đó)", "web": "Mở tin gốc", "": ""}
