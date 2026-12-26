"""Phân biệt TIN CHO THUÊ với bài báo/tin khác có nhắc số tiền (vd. bài về kiện tụng, thuế... có "3,5 triệu đồng")."""
import re
import unicodedata


def _n(s):
    s = unicodedata.normalize("NFD", (s or "").lower().replace("đ", "d").replace("²", "2"))
    return " " + re.sub(r"[^a-z0-9/]+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")) + " "


STRONG = ["cho thue", "phong tro", "nha tro", "pass phong", "pass tro", "pass lai tro", "sang phong", "phong cho thue", "chdv", "can ho dich vu", "phong khep kin",
          "phong rieng", " o ghep ", "ky tuc xa", "studio", "nguyen can", "can ho mini", "chung cu mini", "ccmn", "phong moi xay", "phong trong",
          "con phong", "het phong", "phong dep", "tim nguoi thue", "thue phong", "thue nha", "cho nu thue", "cho nam thue", "share lai"]
WEAK = [" thang ", "/thang", " tr/th", " m2 ", " dien tich", " khep kin", " dieu hoa", " may lanh", " nong lanh", " gac ", " wc ", " coc ",
        " lien he", " lh ", " sdt", " zalo", " gia ", " phong ", "m2", "tr/",
        " trieu ", " full nt ", " khong chung chu ", " 0 chung chu ", " gio tu do ", " may giat ", " tu lanh ", " nuoc nong ",
        " ke bep ", " ban cong ", " cho xe ", " free xe ", " co gac ", " wc rieng ", " dien ", " gia thue ", " phong ngu ", " loai phong "]
NEWS = ["khoi kien", "toa an", " tand ", "cong an", "khoi to", "bat giu", "bi can", "bo luat", "phap luat", "nghia vu thue", "cuc thue",
        "ma so thue", "xuat canh", "boi thuong", "thiet hai", "vu viec", "co quan", "dang ky kinh doanh", "doanh nghiep", "giam doc",
        "bao cao", "thong cao", "chinh phu", "bo truong", "nghi dinh", "thong tu", "quoc hoi", "bi cao", "nguyen don", "ban an",
        "dieu tra", "ke toan", "co phieu", "chung khoan", "ngan hang nha nuoc", "lai suat", "tai khoan", "cuu",
        "nha lap ghep", "lap ghep", "panel", "tron goi", "goi von", "bai hoc van hanh", "chuyen cong tac", " usd ", "trieu usd"]


def is_rental_listing(text, ctx=""):
    """True nếu nội dung giống tin cho thuê/pass phòng. `ctx`: nội dung bài mẹ (dùng cho bình luận)."""
    t = _n(text + " " + (ctx or ""))
    strong = sum(1 for k in STRONG if k in t)
    weak = sum(1 for k in WEAK if k in t)
    news = sum(1 for k in NEWS if k in t)
    if news >= 3 and strong <= 1:
        return False
    if len(t) > 3500 and strong < 2:                 # bài rất dài nhưng gần như không nhắc thuê trọ: bài báo/bài chia sẻ
        return False
    if strong == 0:
        return weak >= 3 and news == 0
    return news < max(3, strong + 2)
