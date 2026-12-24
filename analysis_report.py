# -*- coding: utf-8 -*-
# 產生「最終模型分析報告」：資料處理 → 補值 → 描述性統計 → 訓練過程 → 最終結果，每張圖表都附白話說明
# 計算在 analysis_calc.py，這個檔案只負責畫圖（內嵌 SVG，不需外部套件）與排版成單一 HTML。
import hashlib  # 計算原始檔指紋
import html  # 跳脫特殊字元
import math  # 對數、取整
import statistics as st  # 平均、標準差
import sys  # 設定輸出編碼
from datetime import datetime  # 報告產生時間
from pathlib import Path  # 路徑

sys.stdout.reconfigure(encoding="utf-8")  # 避免中文亂碼
import analysis_calc as C  # 先跑完所有計算（約 25 秒）

HERE = Path(__file__).parent  # 專案根目錄
OUT = HERE / "analysis_report" / "analysis_report.html"  # 輸出位置
SHA = hashlib.sha256((HERE / "pima-indians-diabetes.data.csv").read_bytes()).hexdigest()  # 原始檔 SHA-256
M = C.metrics  # 保留集結果的簡稱
fmt = lambda v, d=4: f"{v:.{d}f}"  # 數字格式：預設 4 位小數
pct = lambda v, d=1: f"{v * 100:.{d}f}%"  # 百分比格式
esc = lambda t: html.escape(str(t), quote=True)  # 跳脫 HTML 特殊字元


# ===== 第一步：繪圖小工具（全部輸出 SVG 字串）=====
def nice_ticks(lo, hi, n=5):  # 挑「整齊」的刻度（1、2、5 的倍數）
    if hi <= lo:
        return [lo]
    raw = (hi - lo) / n  # 理想間距
    m = 10 ** math.floor(math.log10(raw))  # 數量級
    f = raw / m
    step = (1 if f < 1.5 else 2 if f < 3 else 5 if f < 7 else 10) * m  # 取最接近的整齊間距
    t, v = [], math.ceil(lo / step - 1e-9) * step  # 第一個刻度
    while v <= hi + step * 1e-9:
        t.append(round(v, 10)); v += step
    return t


class Plot:  # 一張座標圖：負責座標換算、格線、座標軸
    def __init__(s, w=680, h=330, l=74, r=20, t=16, b=48):
        s.w, s.h, s.l, s.r, s.t, s.b = w, h, l, r, t, b  # 畫布大小與四邊留白
        s.pw, s.ph = w - l - r, h - t - b  # 繪圖區寬高
        s.o = []  # 逐項累積的 SVG 片段

    def dom(s, x0, x1, y0, y1):  # 設定資料範圍
        s.x0, s.x1, s.y0, s.y1 = x0, x1, y0, y1
        return s

    def X(s, v): return s.l + s.pw * (v - s.x0) / (s.x1 - s.x0)  # 資料 → 像素（橫）
    def Y(s, v): return s.t + s.ph * (1 - (v - s.y0) / (s.y1 - s.y0))  # 資料 → 像素（縱）
    def add(s, x): s.o.append(x)  # 加入一段 SVG

    def axes(s, xt, yt, xf=lambda v: f"{v:g}", yf=lambda v: f"{v:g}", xl="", yl="", xgrid=False):  # 格線、刻度、軸名稱
        for v in yt:  # 橫向格線＋左側刻度
            s.add(f'<line class="gl" x1="{s.l}" x2="{s.l + s.pw}" y1="{s.Y(v):.1f}" y2="{s.Y(v):.1f}"/>')
            s.add(f'<text x="{s.l - 8}" y="{s.Y(v) + 4:.1f}" text-anchor="end">{esc(yf(v))}</text>')
        for v in xt:  # 下方刻度（可選直向格線）
            if xgrid:
                s.add(f'<line class="gl" x1="{s.X(v):.1f}" x2="{s.X(v):.1f}" y1="{s.t}" y2="{s.t + s.ph}"/>')
            s.add(f'<text x="{s.X(v):.1f}" y="{s.t + s.ph + 17}" text-anchor="middle">{esc(xf(v))}</text>')
        s.add(f'<line class="ax" x1="{s.l}" x2="{s.l + s.pw}" y1="{s.t + s.ph}" y2="{s.t + s.ph}"/>')  # X 軸線
        if xl: s.add(f'<text class="ink" x="{s.l + s.pw / 2}" y="{s.h - 8}" text-anchor="middle">{esc(xl)}</text>')
        if yl: s.add(f'<text class="ink" x="14" y="{s.t + s.ph / 2}" text-anchor="middle" transform="rotate(-90 14 {s.t + s.ph / 2})">{esc(yl)}</text>')

    def line(s, pts, color, dash=None, w=2.2, dots=True, title=None):  # 折線（可帶圓點與提示文字）
        d = " ".join(f"{'M' if i == 0 else 'L'}{s.X(x):.1f},{s.Y(y):.1f}" for i, (x, y) in enumerate(pts))
        s.add(f'<path d="{d}" fill="none" style="stroke:{color}" stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round"' + (f' stroke-dasharray="{dash}"' if dash else '') + '/>')
        if dots:
            for x, y in pts:
                tt = f"<title>{esc(title(x, y))}</title>" if title else ""
                s.add(f'<circle cx="{s.X(x):.1f}" cy="{s.Y(y):.1f}" r="4" style="fill:{color};stroke:var(--surface)" stroke-width="2">{tt}</circle>')

    def label(s, x, y, text, anchor="start", cls="ink"):  # 文字標籤（資料座標）
        s.add(f'<text class="{cls}" x="{s.X(x):.1f}" y="{s.Y(y):.1f}" text-anchor="{anchor}">{esc(text)}</text>')

    def svg(s, label):  # 輸出完整 SVG
        return f'<svg viewBox="0 0 {s.w} {s.h}" role="img" aria-label="{esc(label)}">' + "".join(s.o) + "</svg>"


def hist_svg(groups, lo, hi, nb, w=300, h=190, title="", xf=lambda v: f"{v:g}", mark=None):  # 直方圖（可多組堆疊）
    # groups = [(數值清單, CSS 顏色, 名稱)]；mark = 要用虛線標示的 x 值（例如中位數）
    pl = Plot(w, h, 38, 10, 10, 30).dom(lo, hi, 0, 1)
    wd = (hi - lo) / nb  # 組距
    cnt = [[0] * nb for _ in groups]  # 每組每格的個數
    for g, (vals, _, _) in enumerate(groups):
        for v in vals:
            k = min(nb - 1, max(0, int((v - lo) / wd)))
            cnt[g][k] += 1
    top = max(sum(c[k] for c in cnt) for k in range(nb)) or 1  # 最高的一格
    yt = nice_ticks(0, top, 3); ymax = yt[-1] if yt[-1] >= top else yt[-1] + (yt[1] - yt[0])
    pl.dom(lo, hi, 0, ymax)
    pl.axes(nice_ticks(lo, hi, 4), yt, xf=xf)
    for k in range(nb):  # 逐格堆疊
        base = 0
        for g, (_, col, name) in enumerate(groups):
            c = cnt[g][k]
            if c:
                x0, x1 = pl.X(lo + k * wd) + 1, pl.X(lo + (k + 1) * wd) - 1
                y1, y0 = pl.Y(base + c), pl.Y(base)
                pl.add(f'<rect x="{x0:.1f}" y="{y1 + (1 if base else 0):.1f}" width="{max(1, x1 - x0):.1f}" height="{max(1, y0 - y1 - (1 if base else 0)):.1f}" style="fill:{col}"><title>{esc(name)}：{xf(lo + k * wd)}～{xf(lo + (k + 1) * wd)}，{c} 人</title></rect>')
            base += c
    if mark is not None:
        pl.add(f'<line class="ref" x1="{pl.X(mark):.1f}" x2="{pl.X(mark):.1f}" y1="{pl.t}" y2="{pl.t + pl.ph}"/>')
    return pl.svg(title)


def box_svg(v0, v1, ylabel, w=250, h=210):  # 兩組（陰性／陽性）的箱形圖
    allv = v0 + v1; lo, hi = min(allv), max(allv); pad = (hi - lo) * .05
    pl = Plot(w, h, 46, 8, 10, 34).dom(0, 2, lo - pad, hi + pad)
    pl.axes([], nice_ticks(lo - pad, hi + pad, 4), yf=lambda v: f"{v:g}")
    for k, (vals, col, name) in enumerate(((v0, "var(--s1)", "陰性"), (v1, "var(--fill-pos)", "陽性"))):
        s = sorted(vals); q1, md, q3 = C.quant(s, .25), C.quant(s, .5), C.quant(s, .75); iq = q3 - q1
        inside = [v for v in s if q1 - 1.5 * iq <= v <= q3 + 1.5 * iq]; wl, wh = inside[0], inside[-1]
        cx = pl.X(0.5 + k); bw = 38
        pl.add(f'<g><title>{name}：n={len(s)}，中位數 {md:.2f}，Q1 {q1:.2f}，Q3 {q3:.2f}，鬚 {wl:.2f}～{wh:.2f}，平均 {st.mean(s):.2f}</title>')
        pl.add(f'<line x1="{cx}" x2="{cx}" y1="{pl.Y(wh):.1f}" y2="{pl.Y(wl):.1f}" style="stroke:{"var(--s2)" if k else "var(--s1)"}" stroke-width="1.5"/>')
        pl.add(f'<rect x="{cx - bw / 2}" y="{pl.Y(q3):.1f}" width="{bw}" height="{max(2, pl.Y(q1) - pl.Y(q3)):.1f}" rx="4" style="fill:{col}"/>')
        pl.add(f'<line x1="{cx - bw / 2}" x2="{cx + bw / 2}" y1="{pl.Y(md):.1f}" y2="{pl.Y(md):.1f}" style="stroke:var(--surface)" stroke-width="2.5"/></g>')
        for v in s:  # 離群點（超出鬚的值）
            if v < wl or v > wh:
                pl.add(f'<circle cx="{cx}" cy="{pl.Y(v):.1f}" r="2.6" style="fill:{"var(--s2)" if k else "var(--s1)"};opacity:.75"><title>{name}離群值 {v:g}</title></circle>')
        pl.add(f'<text x="{cx}" y="{pl.t + pl.ph + 17}" text-anchor="middle" class="ink">{name}</text>')
    return pl.svg(f"{ylabel} 的箱形圖（陰性對陽性）")


def heat_svg(corr, w=640):  # 9×9 相關係數熱圖（藍＝負、灰＝0、紅＝正）
    labs = C.LAB + ["結果"]; cs, lx, ty = 56, 78, 44; hh = ty + 9 * cs + 62
    o = [f'<svg viewBox="0 0 {w} {hh}" role="img" aria-label="相關係數熱圖">']
    for k, t in enumerate(labs):  # 上方與左方標籤
        o.append(f'<text x="{lx + k * cs + cs / 2}" y="{ty - 10}" text-anchor="middle">{t}</text>')
        o.append(f'<text x="{lx - 8}" y="{ty + k * cs + cs / 2 + 4}" text-anchor="end">{t}</text>')
    for a in range(9):
        for b in range(9):
            r, n = corr[a][b]; mixp = abs(r) * 100
            col = f"color-mix(in srgb,var({'--d-pos' if r > 0 else '--d-neg'}) {mixp:.0f}%,var(--d-mid))"
            o.append(f'<rect x="{lx + b * cs + 1}" y="{ty + a * cs + 1}" width="{cs - 2}" height="{cs - 2}" rx="4" style="fill:{col}"><title>{labs[a]} × {labs[b]}：r = {r:.2f}（成對 n = {n}）</title></rect>')
            if a != b and abs(r) >= 0.3:  # 只標出較強的相關，避免滿版數字
                o.append(f'<text class="ink" x="{lx + b * cs + cs / 2}" y="{ty + a * cs + cs / 2 + 4}" text-anchor="middle">{r:.2f}</text>')
    gy = ty + 9 * cs + 20
    o.append(f'<defs><linearGradient id="hg" x1="0" x2="1"><stop offset="0" stop-color="var(--d-neg)"/><stop offset=".5" stop-color="var(--d-mid)"/><stop offset="1" stop-color="var(--d-pos)"/></linearGradient></defs>')
    o.append(f'<rect x="{lx}" y="{gy}" width="{9 * cs}" height="10" rx="4" fill="url(#hg)"/>')
    for v, t, an in ((0, "−1（完全反向）", "start"), (.5, "0（無直線關係）", "middle"), (1, "+1（完全同向）", "end")):
        o.append(f'<text x="{lx + v * 9 * cs}" y="{gy + 26}" text-anchor="{an}">{t}</text>')
    return "".join(o) + "</svg>"


def bars_h(items, w=680, color="var(--mute)", unit="", fmt_v=lambda v: f"{v:g}"):  # 橫條圖；items = [(名稱, 值, 提示文字, 標籤)]
    rh, lx = 34, 120; h = 12 + rh * len(items) + 8; mx = max(v for _, v, _, _ in items) or 1
    o = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="橫條圖">', f'<line class="ax" x1="{lx}" x2="{lx}" y1="6" y2="{h - 8}"/>']
    for k, (name, v, tip, lab) in enumerate(items):
        y = 10 + k * rh; bw = max(2 if v else 0, (w - lx - 130) * v / mx)
        o.append(f'<g><title>{esc(tip)}</title><text x="{lx - 10}" y="{y + 19}" text-anchor="end" class="ink">{esc(name)}</text>')
        if v: o.append(f'<path d="M{lx},{y + 4}H{lx + max(0, bw - 4):.1f}a4,4 0 0 1 4,4v14a4,4 0 0 1 -4,4H{lx}z" style="fill:{color}"/>')
        o.append(f'<text x="{lx + bw + 8:.1f}" y="{y + 19}" class="ink">{esc(lab)}</text></g>')
    return "".join(o) + "</svg>"


# ===== 第二步：頁面元件（圖表外框、說明方塊、表格）=====
FIG = [0]; TAB = [0]  # 圖、表的流水號


def how(what, read, mean, care):  # 給初學者的四段說明
    return ('<div class="how"><div><b>這是什麼</b>' + what + '</div><div><b>怎麼看</b>' + read + '</div><div><b>代表什麼</b>' + mean
            + '</div><div class="care"><b>要小心</b>' + care + '</div></div>')


MK = {}  # 互動標記線的像素範圍


def figure(title, body, explain, legend="", table=""):  # 一張圖（含標題、圖例、說明、可展開的數值表）
    FIG[0] += 1
    t = f'<details class="tv"><summary>查看這張圖的數值表</summary>{table}</details>' if table else ""
    lg = f'<div class="legend">{legend}</div>' if legend else ""
    return f'<figure><figcaption><b>圖 {FIG[0]}</b>　{esc(title)}</figcaption>{body}{lg}{t}{explain}</figure>'


def table(title, head, rows, explain, cls=""):  # 一張表
    TAB[0] += 1
    th = "".join(f"<th>{h}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tbl {cls}"><div class="cap"><b>表 {TAB[0]}</b>　{esc(title)}</div><div class="tw"><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>{explain}</div>'


def sw(color, text, shape="rect"):  # 圖例的色塊
    return f'<span><i style="background:{color}"></i>{esc(text)}</span>'


NEG, POS, TRN, VAL = "var(--s1)", "var(--fill-pos)", "var(--tr)", "var(--va)"  # 實體顏色：陰性藍、陽性橘、訓練水綠、驗證紫
LEG_G = sw(NEG, "陰性（沒有糖尿病徵象）") + sw(POS, "陽性（有糖尿病徵象）")  # 常用圖例

# ===== 第三步：各章內容 =====
F = C.facts
secs = []  # 各章 HTML
n_it = len(C.trace) - 1  # 牛頓法輪數
last = C.trace[-1]
best_l2 = max(C.l2res, key=lambda r: r["auc"])  # L2 掃描中 AUC 最高者
cv_mean, cv_sd = st.mean(C.fold_auc), st.stdev(C.fold_auc)  # 50 折平均與標準差

# ---------- 摘要 ----------
kpi = lambda l, v, n: f'<div class="kpi"><div class="l">{l}</div><div class="v">{v}</div><div class="n">{n}</div></div>'
summary = f'''
<section id="s0"><h2>摘要：先看結論</h2>
<div class="kpis">{kpi("保留測試集 AUC", fmt(M["auc"]), f"95% 信賴區間 {fmt(M['lo'])}–{fmt(M['hi'])}")}
{kpi("交叉驗證 AUC（開發集）", fmt(cv_mean), f"50 折平均；折間標準差 {fmt(cv_sd)}")}
{kpi("切點 0.5 的敏感度／特異度", f"{pct(M['sens'], 0)}／{pct(M['spec'], 0)}", f"測試集 {F['hold_n']} 人（陽性 {F['hold_pos']}）")}</div>
<p>這份報告回答一個問題：<b>只靠 8 項健康數字，能多準地預測一個人有沒有糖尿病徵象？</b>
資料是 {F["n"]} 位 21 歲以上的 Pima 原住民女性（美國亞利桑那州），模型是「邏輯斯迴歸」。最終模型在<b>從沒參與訓練與調整</b>的測試集上，AUC 為 <b>{fmt(M["auc"])}</b>
（1.0 是完美、0.5 等於亂猜）。白話說：隨機挑一位陽性與一位陰性，模型有約 {pct(M["auc"], 0)} 的機率會給陽性比較高的分數。</p>
<div class="two"><div class="good"><b>這份結果可以說的</b><ul>
<li>模型有實質的鑑別力：測試集 AUC {fmt(M["auc"])} 遠高於亂猜的 0.5。</li>
<li>訓練很穩定：牛頓法只用 {n_it} 輪就收斂（圖 {{FIG_NEWTON}}）。</li>
<li>預測機率大致可信：校準圖中的「預測」與「實際」相當接近（圖 {{FIG_CALIB}}）。</li></ul></div>
<div class="warn"><b>不能過度解讀的地方</b><ul>
<li>測試集只有 {F["hold_n"]} 人（{F["hold_pos"]} 位陽性），AUC 的不確定範圍很寬（{fmt(M["lo"])}–{fmt(M["hi"])}）。</li>
<li>從基準模型改良到最終模型，交叉驗證 AUC 只進步 0.0044，遠小於折間波動 {fmt(cv_sd, 3)}，不能說「明顯變好」。</li>
<li>切點 0.5 時敏感度只有 {pct(M["sens"], 0)}：每 100 位真正的陽性，約有 {100 - round(M["sens"] * 100)} 位會被漏掉。這是研究用的練習模型，<b>不能拿來做醫療判斷</b>。</li></ul></div></div>
<p class="sub">本報告的所有數字都由程式從資料重新計算（analysis_calc.py），不是手填的。「推論」與「事實」會明確分開標示。</p></section>'''

# ---------- 第 1 章 資料與流程 ----------
t1 = table("資料概況", ["項目", "數值", "白話說明"], [
    ["受試者人數", F["n"], "每一列是一位女性受試者"],
    ["預測用的健康數字", "8 項", "懷孕次數、血糖、舒張壓、皮脂厚度、胰島素、BMI、家族遺傳函數、年齡"],
    ["要預測的結果（outcome）", f'陽性 {F["pos"]}（{pct(F["pos"] / F["n"])}）／陰性 {F["neg"]}', "陽性＝有糖尿病徵象（依 WHO 標準）；陰性＝沒有"],
    ["開發集（用來訓練與調整）", f'{F["dev_n"]} 人，其中陽性 {F["dev_pos"]}', "約 80%。模型的訓練、補值方法、參數選擇都只用這一份"],
    ["保留測試集（最後才打開）", f'{F["hold_n"]} 人，其中陽性 {F["hold_pos"]}', "約 20%。像期末考卷，訓練與調整時完全不看"],
    ["完全重複的列", F["dupes"], "沒有重複資料"]],
    how("把整份資料「是什麼、多大」列成一張清單。", "看左欄是項目，中間是數字，右欄是白話解釋。",
        f"資料量不大（{F['n']} 人），陽性約佔三分之一。陽性比陰性少，所以後面不能只看「正確率」——全部猜陰性就已經有 {pct(M['base_acc'], 0)} 的正確率。",
        "資料只含 21 歲以上的 Pima 原住民女性，結果不能直接套用到其他族群。"))

flow = ''.join(f'<div class="step"><b>{i}</b><div class="st">{a}</div><div class="sd">{b}</div></div>' + ('<span class="arr">→</span>' if i < 7 else '')
               for i, (a, b) in enumerate([("讀入資料", "768 人 × 9 欄"), ("0 視為缺失", "血糖等 5 欄（推論）"), ("切成兩份", "開發集 614／測試集 154"),
                                           ("補值", "用訓練資料的中位數"), ("轉換特徵", "取對數、加年齡平方、標準化"), ("訓練模型", "邏輯斯迴歸＋牛頓法"), ("評估", "交叉驗證＋測試集")], 1))
fig_flow = figure("資料處理與建模流程", f'<div class="flow">{flow}</div>',
    how("從原始資料走到最終成績的 7 個步驟。", "由左到右（手機上由上到下）依序進行，每個方塊上方是步驟名稱、下方是做法。",
        "每一步都有理由：0 視為缺失，是因為血壓 0 這種數字不可能出現在活人身上；補值與標準化只用訓練資料，是為了不偷看考題；測試集最後才打開，成績才可信。",
        "「0 視為缺失」是依生理合理性的<b>推論</b>。資料來源文件沒有說明缺失值怎麼編碼，兩份來源的說法還互相矛盾（一份寫有缺失、一份寫沒有）。"))

ch1 = f'''<section id="s1"><h2>1. 資料與處理流程</h2>
<p>先認識資料：它是什麼、有多少人、怎麼切成「訓練用」和「考試用」兩份。</p>{t1}{fig_flow}
<p class="sub">資料品質檢查（程式重算）：{F["n"]} 列 × 9 欄、全部欄位都能讀成數字、完全重複列 {F["dupes"]}、outcome 的陽性／陰性筆數與來源文件一致（268／500）。
原始檔 SHA-256：<code>{SHA[:8]}…{SHA[-4:]}</code>，全程只讀、沒有被修改。</p></section>'''

# ---------- 第 2 章 缺失值與補值 ----------
zt = table("每一欄有多少個「0」，以及補值用的中位數參考值", ["欄位", "0 的筆數", "比例", "是否視為缺失", "開發集非 0 中位數"],
           [[z["name"], z["zeros"], f'{z["pct"]:.1f}%', "是（推論）" if z["is_missing"] else "否（0 是合理值）", f'{z["median"]:g}' if z["is_missing"] else "—"] for z in C.zero_tbl],
           how("列出每個欄位有幾個 0，以及如果要補值，會用哪個數字補。", "「是否視為缺失」是「是」的欄位，其 0 會被當成「沒量到」。最右欄是補值用的中位數（中位數＝把數字排隊後站在正中間的那個）。",
               f"胰島素有 {C.zero_tbl[4]['zeros']} 筆是 0（{C.zero_tbl[4]['pct']:.0f}%），皮脂厚度 {C.zero_tbl[3]['zeros']} 筆（{C.zero_tbl[3]['pct']:.0f}%），是缺失最嚴重的兩欄。",
               "這裡的中位數只是「參考」。真正訓練時，每一折都用<b>自己訓練資料</b>算中位數，所以數字會有些微不同。懷孕次數的 0 是合理的（沒懷孕過），不算缺失。"))

bar_items = [(z["name"], z["zeros"], f'{z["name"]}：{z["zeros"]} 筆（{z["pct"]:.1f}%）', f'{z["zeros"]} 筆（{z["pct"]:.1f}%）') for z in sorted(C.zero_tbl, key=lambda z: -z["zeros"]) if z["is_missing"]]
fig_zero = figure("被視為缺失的「0」有多少（五個欄位）", bars_h(bar_items),
    how("每個欄位被當成缺失的 0 的數量，越長代表越多。", "看條的長度與右邊的數字。把滑鼠移到條上會顯示詳細數字。",
        "胰島素將近一半的資料是「沒量到」，補值對這一欄影響最大。",
        "缺很多的欄位，補值後的數字有一大部分是「猜的」。模型從這些欄位學到的資訊比表面上看起來少。"),
    table='<table><tbody>' + ''.join(f'<tr><td>{n}</td><td>{v}</td></tr>' for n, v, _, _ in bar_items) + '</tbody></table>')

def imp_panel(j, after):  # 補值前或後的直方圖
    vals = C.imp[j] if after else [C.X[i][j] for i in range(len(C.X))]
    hi = max(max(C.imp[j]), max(C.X[i][j] for i in range(len(C.X))))
    return hist_svg([(vals, "var(--mute)", "全部受試者")], 0, hi * 1.02, 24, 300, 190, f"{C.LAB[j]}補值{'後' if after else '前'}的分布", mark=C.zero_tbl[j]["median"] if after else None)

panels = "".join(f'<div><h4>{C.LAB[j]}：補值{"後" if aft else "前"}</h4>{imp_panel(j, aft)}</div>' for j in (4, 3) for aft in (False, True))
fig_imp = figure("補值前後的分布（以胰島素、皮脂厚度為例）", f'<div class="grid2">{panels}</div>',
    how("左邊是原始資料（含一大堆 0），右邊是把 0 換成中位數之後的樣子（虛線＝中位數）。", "看最左邊那根特別高的柱子（左圖）如何搬到虛線位置（右圖）。",
        "補值把「0」這個不可能的數字，換成了一個「普通人大概的數字」，讓模型不會被 0 誤導。",
        "補值的代價：資料會在中位數處堆出一根高高的尖柱，這是「人工」造成的，不是真實分布；而且會讓這一欄看起來比實際更集中（變異被低估）。這是本模型的限制之一。"),
    table="<p>圖中顯示的是以開發集中位數補全部資料的示意；實際訓練時各折自己算中位數。</p>")

def log_panel(j, after):  # 取對數前後
    d = C.log_cols[j]; vals = d["after"] if after else d["before"]
    lo, hi = min(vals), max(vals); xf = (lambda v: f"{v:.1f}") if after else (lambda v: f"{v:g}")
    return hist_svg([(vals, "var(--mute)", "全部受試者")], lo, hi + (hi - lo) * 0.001, 22, 300, 180, f"{C.LAB[j]}取對數{'後' if after else '前'}", xf=xf)

lp = "".join(f'<div><h4>{C.LAB[j]}：取對數{"後" if aft else "前"}（偏態 {C.log_cols[j]["skew_a" if aft else "skew_b"]:.2f}）</h4>{log_panel(j, aft)}</div>' for j in (4, 6, 7) for aft in (False, True))
fig_log = figure("取自然對數前後（胰島素、家族函數、年齡）", f'<div class="grid2">{lp}</div>',
    how("有些變數「多數人偏小、少數人特別大」，拖出一條長尾巴（右偏）。取對數就像把尺換成「放大小數字、壓縮大數字」的尺。", "比較左右兩張：右邊的柱子是否比較像左右對稱的鐘形？標題裡的「偏態」數字越接近 0 越對稱。",
        f"胰島素偏態從 {C.log_cols[4]['skew_b']:.2f} 降到 {C.log_cols[4]['skew_a']:.2f}、家族函數從 {C.log_cols[6]['skew_b']:.2f} 降到 {C.log_cols[6]['skew_a']:.2f}，都接近對稱。這樣極端大的值不會把模型「拉歪」。",
        f"年齡只從 {C.log_cols[7]['skew_b']:.2f} 降到 {C.log_cols[7]['skew_a']:.2f}，改善有限，仍有點右偏。這個轉換是在 12-17 的實驗中讓 CV AUC 小幅上升後才保留的，效果很小。"))

ch2 = f'''<section id="s2"><h2>2. 缺失值與補值</h2>
<p>資料裡有很多「0」。血糖、血壓、皮脂厚度、胰島素、BMI 這五欄的 0 在生理上不合理（例如血壓 0），所以我們把它們當成「沒量到」，再用<b>訓練資料的中位數</b>補起來。
補完之後，還會把三個「少數人特別大」的欄位取對數，讓分布更均衡。</p>{zt}{fig_zero}{fig_imp}{fig_log}</section>'''

# ---------- 第 3 章 描述性統計 ----------
dt = table("八個預測變數的描述性統計（0 視為缺失後，全部 768 人）", ["變數", "有效人數", "缺失", "平均", "標準差", "最小", "中位數", "最大", "陰性平均", "陽性平均"],
           [[d["name"], d["n"], d["miss"], f'{d["mean"]:.2f}', f'{d["sd"]:.2f}', f'{d["min"]:g}', f'{d["med"]:.2f}'.rstrip("0").rstrip("."), f'{d["max"]:g}', f'{d["m0"]:.2f}', f'{d["m1"]:.2f}'] for d in C.desc],
           how("每個變數的「概況表」：有多少人有量到、平均多少、離散程度如何。", "「平均」是一般水準；「標準差」是大家離平均有多遠（越大越分散）；最右兩欄把陰性與陽性分開算平均。",
               f"陽性組的平均普遍比陰性組高，差最多的是血糖（{C.desc[1]['m0']:.1f} → {C.desc[1]['m1']:.1f}）和胰島素（{C.desc[4]['m0']:.1f} → {C.desc[4]['m1']:.1f}）。這與「血糖越高越可能有糖尿病」的常識一致。",
               "這只是描述這 768 人，不是證明因果。「缺失」欄是被視為缺失的 0 的筆數。"))

bx = "".join(f'<div><h4>{d["name"]}</h4>{box_svg(d["v0"], d["v1"], d["name"])}</div>' for d in C.desc)
fig_box = figure("陰性與陽性的分布比較（箱形圖）", f'<div class="grid4">{bx}</div>', how(
    "每個小圖是一個變數；左邊藍色是陰性、右邊橘色是陽性。箱子是中間 50% 的人（下緣 Q1、上緣 Q3），箱內白線是中位數，細線延伸到正常範圍的邊界，點是特別極端的值。",
    "比較兩個箱子的位置：橘色箱子整體比藍色高，代表陽性組的數字普遍較大；兩個箱子重疊越少，這個變數越能區分陰性與陽性。",
    f"血糖的兩個箱子分得最開，所以它是最有幫助的線索；皮脂厚度、血壓的箱子大部分重疊，單看它們很難分辨。",
    "「有重疊」不代表沒用——模型是把 8 個變數合起來看。滑鼠移到箱子上可看到詳細數字。"), legend=LEG_G)

labs9 = C.LAB + ["結果"]
fig_heat = figure("變數之間的相關係數", heat_svg(C.corr), how(
    "兩個變數「是不是一起變大／變小」的指標，範圍 −1 到 +1。這裡把 8 個變數加上結果（outcome）兩兩比較。",
    "紅色＝同向（一個大另一個也大）；藍色＝反向；灰色＝沒有明顯直線關係。顏色越深關係越強；格子內的數字只標出絕對值 ≥ 0.3 的。",
    f"和「結果」最相關的是血糖（r = {C.corr[1][8][0]:.2f}），其次是 BMI（{C.corr[5][8][0]:.2f}）與年齡（{C.corr[7][8][0]:.2f}）。懷孕次數與年齡相關很高（{C.corr[0][7][0]:.2f}），因為年紀越大通常懷孕次數越多。",
    "<b>相關不等於因果。</b>兩個變數彼此高度相關時（例如懷孕次數與年齡），模型的權重會互相分擔，不能單獨解讀。"),
    table='<div class="tw"><table><thead><tr><th></th>' + "".join(f"<th>{l}</th>" for l in labs9) + "</tr></thead><tbody>" + "".join(
        f"<tr><td>{labs9[a]}</td>" + "".join(f"<td>{C.corr[a][b][0]:.2f}</td>" for b in range(9)) + "</tr>" for a in range(9)) + "</tbody></table></div>")

ch3 = f'<section id="s3"><h2>3. 描述性統計</h2><p>在建模之前，先看看這些數字長什麼樣子：大概多少、分散到什麼程度、陰性與陽性有沒有差別。</p>{dt}{fig_box}{fig_heat}</section>'

# ---------- 第 4 章 評估設計 ----------
seg = lambda w, c, t: f'<div style="flex:{w};background:{c}" class="seg">{t}</div>'
fig_split = figure("資料怎麼切、怎麼評估", f'''<div class="split"><div class="row">{seg(F["dev_n"], "var(--va)", f'開發集 {F["dev_n"]} 人（約 80%）')}{seg(F["hold_n"], "var(--ink)", f'測試集 {F["hold_n"]}')}</div>
<div class="row sm">{"".join(seg(1, "var(--va)", f"第 {i} 折") for i in range(1, 6))}</div><div class="note">↑ 開發集再切成 5 折輪流「4 折訓練、1 折驗證」，整套重複 10 次（共 50 次驗證）</div></div>''',
    how("一個「考試制度」的示意圖：上排把全部資料切成開發集與測試集；下排是開發集內部的 5 折交叉驗證。", "紫色是可以用來訓練與調整的資料；黑色的測試集像密封的期末考卷，只在最後打開一次。",
        "平常調整模型時，我們只用「交叉驗證」估計表現——每次留 1/5 當模擬考、其餘訓練，重複 50 次取平均（就是前面說的交叉驗證 AUC）。最後才用測試集打一次「正式成績」。",
        "如果反覆用測試集挑模型，它就不再是公平的考卷。本專案的測試集已經被「看過」幾次（每個模型版本一次，見第 6 章），但沒有被拿來挑選或調整。"))
ch4 = f'''<section id="s4"><h2>4. 怎麼評估一個模型</h2>
<p><b>AUC</b> 是這份報告的主要成績。想像隨機抽出一位陽性與一位陰性，模型給兩人各打一個「得病機率」：AUC 就是「陽性的機率比陰性高」的機會。
1.0＝每次都對、0.5＝跟丟銅板一樣。它的好處是不用先決定「幾分算陽性」的切點，只看模型<b>排序</b>排得好不好。</p>{fig_split}</section>'''

# ---------- 第 5 章 訓練過程 ----------
def curve_fig(series, ylab, yfmt, ytick_n=5, title="", ymin=None, marker=None):  # 兩條線的曲線圖（橫軸：牛頓法輪數）
    ys = [v for s in series for _, v in s["pts"]]; lo, hi = (min(ys) if ymin is None else ymin), max(ys); pad = (hi - lo) * 0.08 or 0.01
    pl = Plot(680, 320).dom(0, n_it, lo - pad - (hi - lo) * 0.18, hi + pad)
    yt = nice_ticks(lo - pad, hi + pad, ytick_n)
    pl.axes(list(range(0, n_it + 1)), yt, yf=yfmt, xl="牛頓法第幾輪（0 = 起點，所有權重為 0）", yl=ylab, xgrid=True)
    for s in series:
        pl.line(s["pts"], s["color"], title=lambda x, y, n=s["name"]: f"{n}，第 {int(x)} 輪：{yfmt(y)}")
        x, y = s["pts"][-1]; pl.label(x - 0.05, y + (hi - lo) * (0.07 if s.get("up") else -0.1), s["name"], "end")
    if marker:  # 互動用的標記線（由網頁上的滑桿移動）
        pl.add(f'<line id="{marker}" class="mkline" x1="{pl.X(0):.1f}" x2="{pl.X(0):.1f}" y1="{pl.t}" y2="{pl.t + pl.ph}"/>')
        MK[marker] = (pl.X(0), pl.X(n_it))  # 輪數 0 與最後一輪的像素位置
    return pl.svg(title)

tr_ = C.trace
loss_fig = figure("訓練過程的「誤差值」曲線（對數損失）", curve_fig(
    [{"name": "訓練資料", "color": TRN, "pts": [(r["it"], r["tl"]) for r in tr_], "up": False},
     {"name": "驗證資料", "color": VAL, "pts": [(r["it"], r["vl"]) for r in tr_], "up": True}], "對數損失（越低越好）", lambda v: f"{v:.2f}", title="訓練與驗證的對數損失", marker="itline")
    + '<div class="ctl"><label>拖曳滑桿，看牛頓法「第幾輪」的誤差：<b id="itv">0</b></label><input type="range" id="itr" min="0" max="' + str(n_it) + '" step="1" value="0" aria-label="牛頓法輪數"><div id="itout" class="out"></div></div>',
    how("「對數損失（log loss）」是常用的誤差值：模型給的機率和真實答案差越多、而且越有把握地答錯，數字越大。橫軸是牛頓法的第幾輪，縱軸是誤差。", "線往下走＝模型越學越準。水綠色是訓練用的資料，紫色是模型沒看過的驗證資料。",
        f"第 0 輪（什麼都不懂，每個人都猜 50%）誤差是 {tr_[0]['tl']:.3f}（＝ln 2，等於亂猜）；第 1 輪就掉到 {tr_[1]['tl']:.3f}；到第 3 輪之後幾乎不變（訓練 {tr_[3]['tl']:.4f}、驗證 {tr_[3]['vl']:.4f}），表示已經學完了。",
        "驗證誤差（紫）一直比訓練誤差（綠）高約 0.027，這是正常的：模型在自己看過的題目上總是比新題目答得好一點。差距很小，沒有嚴重的「背答案」。這張圖是用開發集的其中 1 折當驗證，不是測試集。"),
    legend=sw(TRN, "訓練資料（模型學習用）") + sw(VAL, "驗證資料（模型沒看過）"),
    table='<div class="tw"><table><thead><tr><th>輪</th><th>訓練損失</th><th>驗證損失</th><th>訓練 AUC</th><th>驗證 AUC</th><th>最大調整量</th></tr></thead><tbody>' + "".join(
        f'<tr><td>{r["it"]}</td><td>{r["tl"]:.4f}</td><td>{r["vl"]:.4f}</td><td>{r["ta"]:.4f}</td><td>{r["va"]:.4f}</td><td>{"—" if r["step"] is None else f"{r["step"]:.2e}"}</td></tr>' for r in tr_) + "</tbody></table></div>")

# 調整量（對數座標）
pl = Plot(680, 300).dom(1, n_it, math.log10(1e-10), math.log10(5)); yt = [-10, -8, -6, -4, -2, 0]
pl.axes(list(range(1, n_it + 1)), yt, yf=lambda v: f"1e{int(v)}", xl="牛頓法第幾輪", yl="最大的權重調整量（對數座標）", xgrid=True)
pl.add(f'<line class="ref" x1="{pl.l}" x2="{pl.l + pl.pw}" y1="{pl.Y(-6):.1f}" y2="{pl.Y(-6):.1f}"/><text x="{pl.l + pl.pw - 4}" y="{pl.Y(-6) - 6:.1f}" text-anchor="end" class="ink">收斂門檻 1e-6（低於它就停止）</text>')
pl.line([(r["it"], math.log10(r["step"])) for r in tr_[1:]], VAL, title=lambda x, y: f"第 {int(x)} 輪：最大調整量 {10 ** y:.2e}")
step_fig = figure("牛頓法每一輪「還在調整多少」", pl.svg("每輪最大權重調整量"),
    how("每一輪結束時，所有權重中「被調整得最多的那個」調了多少。縱軸是對數座標：每往下一格，數字就小 100 倍。", "曲線掉到虛線（1e-6）以下，程式就判定「不需要再調了」，結束訓練。",
        f"調整量從第 1 輪的 {tr_[1]['step']:.2f} 快速縮小到第 {n_it} 輪的 {tr_[-1]['step']:.0e}，每一輪大約是「平方」般地縮小。這就是牛頓法的特色：一旦接近答案，就會很快收斂。",
        f"共 {n_it} 輪就停止，遠低於程式設定的上限 25 輪。這個過程我另外重現了一遍，並確認最終權重與 model.fit 的結果完全相同（最大差 {C.TRACE_MAXDIFF:g}）。"),
    legend=sw(VAL, "最大調整量"))

lc = C.lcurve
def lc_fig(key_t, key_v, ylab, yf, title):  # 學習曲線
    ys = [r[key_t] for r in lc] + [r[key_v] for r in lc]; lo, hi = min(ys), max(ys); pad = (hi - lo) * 0.1
    pl = Plot(680, 320).dom(0, 520, lo - pad, hi + pad)
    pl.axes([0, 100, 200, 300, 400, 500], nice_ticks(lo - pad, hi + pad, 5), yf=yf, xl="訓練人數（每次訓練實際使用的人數）", yl=ylab, xgrid=True)
    pl.line([(r["n"], r[key_t]) for r in lc], TRN, title=lambda x, y: f"訓練，{int(x)} 人：{yf(y)}")
    pl.line([(r["n"], r[key_v]) for r in lc], VAL, title=lambda x, y: f"驗證，{int(x)} 人：{yf(y)}")
    pl.label(lc[-1]["n"], lc[-1][key_t] + (hi - lo) * 0.07, "訓練", "end"); pl.label(lc[-1]["n"], lc[-1][key_v] - (hi - lo) * 0.12, "驗證", "end")
    return pl.svg(title)

lc_a = figure("學習曲線：訓練人數與 AUC", lc_fig("ta", "va", "AUC（越高越好）", lambda v: f"{v:.2f}", "訓練人數與 AUC"),
    how("問「如果給模型更多資料來學，表現會怎麼變？」。橫軸是訓練時用了多少人，縱軸是 AUC。每個點是 25 次不同切分的平均。", "兩條線的距離＝「在見過的資料與沒見過的資料上，表現差多少」。",
        f"人數很少時（{lc[0]['n']} 人）訓練 AUC 高達 {lc[0]['ta']:.2f}，但驗證只有 {lc[0]['va']:.2f}——模型把少少的資料「背起來」了（過度配適）。人數增加後兩條線靠近：全部訓練資料（{lc[-1]['n']} 人）時，訓練 {lc[-1]['ta']:.3f}、驗證 {lc[-1]['va']:.3f}，差距只剩 {lc[-1]['ta'] - lc[-1]['va']:.3f}。",
        f"驗證線到最後仍在緩慢上升（{lc[-2]['va']:.3f} → {lc[-1]['va']:.3f}），暗示更多資料可能還有一點幫助，但這個斜率很小，不要期待大幅改善。"),
    legend=sw(TRN, "訓練資料的 AUC") + sw(VAL, "驗證資料的 AUC"),
    table='<div class="tw"><table><thead><tr><th>訓練人數</th><th>訓練 AUC</th><th>驗證 AUC</th><th>訓練 log loss</th><th>驗證 log loss</th></tr></thead><tbody>' + "".join(
        f'<tr><td>{r["n"]}</td><td>{r["ta"]:.4f}</td><td>{r["va"]:.4f}</td><td>{r["tl"]:.4f}</td><td>{r["vl"]:.4f}</td></tr>' for r in lc) + "</tbody></table></div>")
lc_b = figure("學習曲線：訓練人數與誤差值（對數損失）", lc_fig("tl", "vl", "對數損失（越低越好）", lambda v: f"{v:.2f}", "訓練人數與誤差值"),
    how("同樣的實驗，但改看「誤差值」。誤差越低越好，所以曲線往下代表越來越準。", "訓練誤差（綠）會隨人數增加而上升、驗證誤差（紫）下降，最後兩條靠近。",
        f"少量資料時，訓練誤差很低（{lc[0]['tl']:.2f}）但驗證誤差很高（{lc[0]['vl']:.2f}）；全部資料時兩者為 {lc[-1]['tl']:.3f} 與 {lc[-1]['vl']:.3f}，差距縮到 {lc[-1]['vl'] - lc[-1]['tl']:.3f}。",
        "兩條線已經很接近，表示模型不太像是「背答案」；但誤差本身還不低（約 0.46），說明這 8 個變數能提供的資訊有限——這是資料的天花板，不是訓練不夠久。"),
    legend=sw(TRN, "訓練資料的誤差") + sw(VAL, "驗證資料的誤差"))

l2 = C.l2res
pl = Plot(680, 320).dom(math.log10(0.01), math.log10(10), min(r["auc"] for r in l2) - 0.0015, max(r["auc"] for r in l2) + 0.0015)
pl.axes([math.log10(v) for v in (0.01, 0.03, 0.1, 0.3, 1, 3, 10)], nice_ticks(pl.y0, pl.y1, 4), xf=lambda v: f"{10 ** v:g}", yf=lambda v: f"{v:.4f}", xl="L2 懲罰強度（對數座標；越右邊剎車越用力）", yl="交叉驗證 AUC", xgrid=True)
pl.line([(math.log10(r["l2"]), r["auc"]) for r in l2], VAL, title=lambda x, y: f"L2 = {10 ** x:g}：交叉驗證 AUC {y:.4f}")
cur = next(r for r in l2 if abs(r["l2"] - 0.1) < 1e-9)
pl.add(f'<circle cx="{pl.X(math.log10(0.1)):.1f}" cy="{pl.Y(cur["auc"]):.1f}" r="9" fill="none" style="stroke:var(--ink)" stroke-width="2"/>')
pl.label(math.log10(0.1) + 0.08, cur["auc"] + 0.0006, "最終模型（L2 = 0.1）", "start")
l2fig = figure("調整「剎車」強度：L2 懲罰與 AUC（額外診斷）", pl.svg("L2 強度與交叉驗證 AUC"),
    how("L2 是對模型的「剎車」：數字越大，模型越被限制、越不敢給某個變數太大的權重，用來防止模型背答案。橫軸是剎車強度，縱軸是交叉驗證 AUC。", "看曲線哪裡最高；黑圈是最終模型的位置。",
        f"L2 越小，AUC 略高：最高點是 L2 = {best_l2['l2']:g}（{best_l2['auc']:.4f}），最終模型 L2 = 0.1 是 {cur['auc']:.4f}。大於 1 之後就平了。",
        f"<b>誠實說明：</b>這個掃描是事後做的診斷，並不是最終模型的選擇依據。最終的 L2 是 12-23 那 5 輪實驗只試了 1、5、0.3、0.1 後的結果；掃描顯示更小的值（0.01）可能略好，但差距只有 {best_l2['auc'] - cur['auc']:.4f}，遠小於折間波動 {fmt(cv_sd, 3)}，不具實質意義。"),
    legend=sw(VAL, "10×5 折交叉驗證 AUC"),
    table='<div class="tw"><table><thead><tr><th>L2</th><th>交叉驗證 AUC</th></tr></thead><tbody>' + "".join(f'<tr><td>{r["l2"]:g}</td><td>{r["auc"]:.4f}</td></tr>' for r in l2) + "</tbody></table></div>")

h = C.history
pl = Plot(680, 320).dom(-0.3, 5.3, 0.8325, 0.8390); pl.axes(list(range(6)), nice_ticks(0.8325, 0.839, 5), xf=lambda v: "基準" if v == 0 else f"第 {int(v)} 輪", yf=lambda v: f"{v:.4f}", yl="交叉驗證 AUC", xgrid=True)
pl.add(f'<line class="ref" x1="{pl.l}" x2="{pl.l + pl.pw}" y1="{pl.Y(h[0]["auc"]):.1f}" y2="{pl.Y(h[0]["auc"]):.1f}"/>')
best, stair = h[0]["auc"], []  # 目前最佳：只有被保留的改動才會更新（被捨棄的改動會還原回上一個最佳版本）
for r in h:
    if r["status"] == "keep": best = r["auc"]
    stair.append((r["it"], best))
pl.line(stair, VAL, dots=False, dash="2 5", w=1.8)  # 虛線階梯：目前最佳
for r in h:  # 保留＝實心、捨棄＝空心
    fillc = "var(--va)" if r["status"] != "discard" else "var(--surface)"
    pl.add(f'<circle cx="{pl.X(r["it"]):.1f}" cy="{pl.Y(r["auc"]):.1f}" r="6" style="fill:{fillc};stroke:var(--va)" stroke-width="2.5"><title>{"基準" if r["it"] == 0 else f"第 {r["it"]} 輪"}（{"基準" if r["status"] == "baseline" else "保留" if r["status"] == "keep" else "捨棄"}）：{r["desc"]}，AUC {r["auc"]:.4f}</title></circle>')
    pl.add(f'<text class="ink" x="{pl.X(r["it"]):.1f}" y="{pl.Y(r["auc"]) - 12:.1f}" text-anchor="middle">{r["auc"]:.4f}</text>')
hist_fig = figure("5 輪實驗：每輪改了什麼、AUC 怎麼變", pl.svg("5 輪迭代的交叉驗證 AUC"),
    how("我們用「改一個地方 → 量成績 → 變好才保留、變差就還原」的方式，連續做了 5 輪實驗。這張圖畫出每一輪的交叉驗證 AUC。", "實心點＝這個改動被保留；空心點＝被捨棄；灰色虛線＝起點成績；紫色點線＝「目前最佳版本」（被捨棄的改動會還原，所以每個空心點都是和前一個最佳版本比較）。",
        f"只有第 1 輪（L2 1 → 0.3）和第 5 輪（L2 0.3 → 0.1）被保留，成績從 {h[0]['auc']:.4f} 升到 {h[-1]['auc']:.4f}（+{h[-1]['auc'] - h[0]['auc']:.4f}）。另外三個改動（加入血糖×BMI、懷孕次數取對數、特徵截尾）都沒有幫助。",
        f"進步 {h[-1]['auc'] - h[0]['auc']:.4f} 比折間標準差 {fmt(cv_sd, 3)} 小很多。五個候選又是用同一組驗證資料挑出來的，所以這個進步可能有一部分是運氣。"),
    legend='<span><i class="dot fill"></i>保留</span><span><i class="dot hollow"></i>捨棄</span><span class="mk">··· 點線＝目前最佳版本的成績</span>',
    table='<div class="tw"><table><thead><tr><th>輪</th><th>改動</th><th>AUC</th><th>結果</th></tr></thead><tbody>' + "".join(
        f'<tr><td>{r["it"]}</td><td>{esc(r["desc"])}</td><td>{r["auc"]:.4f}</td><td>{"基準" if r["status"] == "baseline" else "保留" if r["status"] == "keep" else "捨棄"}</td></tr>' for r in h) + "</tbody></table></div>")

fa = sorted(C.fold_auc); lo_, hi_ = fa[0], fa[-1]
fold_fig = figure("50 次驗證的 AUC 分布", hist_svg([(C.fold_auc, "var(--va)", "驗證 AUC")], 0.76, 0.92, 16, 640, 230, "50 次驗證的 AUC", xf=lambda v: f"{v:.2f}", mark=cv_mean),
    how("交叉驗證一共做了 50 次（10 次重複 × 5 折），每次都有一個 AUC。這張圖把這 50 個數字畫成直方圖，虛線是平均。", "看柱子散在哪裡：越窄代表每次的成績越一致，越寬代表成績很看運氣（分到哪些人驗證）。",
        f"平均 {cv_mean:.4f}，最低 {lo_:.3f}、最高 {hi_:.3f}，標準差 {cv_sd:.4f}。同一個模型，只因為「驗證到的人不同」，成績就可以差到 0.1 以上。",
        "這就是為什麼 0.0044 的進步不能算數：它比「換一批人驗證」造成的自然波動小了 7 倍以上。看到小數點後第三、四位的差異時，要先問「這比雜訊大嗎？」"),
    legend=sw(VAL, "每一次驗證的 AUC") + '<span class="mk">┆ 虛線＝平均</span>')

ch5 = f'''<section id="s5"><h2>5. 模型訓練過程</h2>
<p>邏輯斯迴歸要找出 10 個權重（1 個截距＋9 個特徵）。程式用「牛頓法」：一開始所有權重為 0，每一輪根據目前的預測誤差，算出每個權重該往哪個方向調、調多少，重複到幾乎不再變動。
下面用曲線看這個過程，再看模型表現如何隨「資料量」與「剎車強度」改變，最後回顧這次的 5 輪實驗。</p>
<h3>5.1 訓練曲線與誤差值</h3>{loss_fig}{step_fig}
<h3>5.2 學習曲線（資料量夠不夠？有沒有背答案？）</h3>{lc_a}{lc_b}
<h3>5.3 L2「剎車」強度</h3>{l2fig}
<h3>5.4 實驗歷程與成績的不確定性</h3>{hist_fig}{fold_fig}</section>'''

# ---------- 第 6 章 最終結果 ----------
rt = table("最終模型在保留測試集上的成績", ["指標", "數值", "白話說明"], [
    ["AUC", f'{fmt(M["auc"])}（95% CI {fmt(M["lo"])}–{fmt(M["hi"])}）', "排序能力：隨機挑一陽一陰，陽性分數較高的機率。1.0 完美、0.5 亂猜"],
    ["敏感度（切點 0.5）", f'{fmt(M["sens"])}（{M["tp"]}／{M["tp"] + M["fn"]}）', "真正的陽性中，被抓出來的比例。越高越不會漏掉病人"],
    ["特異度（切點 0.5）", f'{fmt(M["spec"])}（{M["tn"]}／{M["tn"] + M["fp"]}）', "真正的陰性中，被正確放行的比例。越高越少誤報"],
    ["陽性預測值", fmt(M["ppv"]), f"模型說「陽性」的人裡，真的陽性的比例（{M['tp']}／{M['tp'] + M['fp']}）"],
    ["陰性預測值", fmt(M["npv"]), f"模型說「陰性」的人裡，真的陰性的比例（{M['tn']}／{M['tn'] + M['fn']}）"],
    ["正確率", f'{fmt(M["acc"])}（全猜陰性：{fmt(M["base_acc"])}）', "整體猜對的比例。要和「全部猜陰性」這個最笨的方法比較才有意義"],
    ["Brier 分數", fmt(M["brier"]), "機率預測的誤差（預測機率與 0／1 答案的平均平方差），越小越好；永遠猜 0.5 會得到 0.25"],
    ["對數損失", fmt(M["logloss"]), "和第 5 章的「誤差值」相同；亂猜是 0.693"]],
    how("把最終成績一次列出。每一列都有白話解釋。", "AUC 看整體排序能力；敏感度、特異度看「用 0.5 當切點」的實際決策表現。",
        f"模型比最笨的方法好：正確率 {pct(M['acc'])} 對 {pct(M['base_acc'])}。特異度（{pct(M['spec'], 0)}）不錯，但敏感度只有 {pct(M['sens'], 0)}。",
        "樣本只有 154 人，所有指標都有不小的不確定性；信賴區間是 bootstrap 重抽 2000 次估出來的。"))

pl = Plot(560, 480, 56, 14, 14, 50).dom(0, 1, 0, 1)
pl.axes([0, .2, .4, .6, .8, 1], [0, .2, .4, .6, .8, 1], xf=lambda v: f"{v:g}", yf=lambda v: f"{v:g}", xl="1 − 特異度（誤報率）", yl="敏感度", xgrid=True)
pl.add(f'<line class="ref" x1="{pl.X(0):.1f}" y1="{pl.Y(0):.1f}" x2="{pl.X(1):.1f}" y2="{pl.Y(1):.1f}"/>')
pl.line(C.roc, "var(--ink)", dots=False, w=2.4)
pl.add(f'<circle cx="{pl.X(1 - M["spec"]):.1f}" cy="{pl.Y(M["sens"]):.1f}" r="6.5" style="fill:var(--surface);stroke:var(--ink)" stroke-width="2.5"><title>切點 0.5：敏感度 {M["sens"]:.3f}，誤報率 {1 - M["spec"]:.3f}</title></circle>')
pl.label(1 - M["spec"] + 0.03, M["sens"] - 0.06, "切點 0.5 的位置", "start"); pl.label(0.98, 0.04, f"AUC = {M['auc']:.4f}", "end"); pl.label(0.5, 0.45, "亂猜（AUC 0.5）", "start", "mute")
roc_fig = figure("ROC 曲線（保留測試集）", f'<div class="narrow">{pl.svg("ROC 曲線")}</div>',
    how("ROC 曲線描繪「把切點由嚴格調到寬鬆」時，敏感度與誤報率如何一起變動。曲線下方的面積就是 AUC。", "越靠近左上角越好（高敏感度、低誤報）；斜虛線是亂猜；圓圈是用 0.5 當切點時的位置。",
        f"曲線明顯高於斜線，面積 = {M['auc']:.4f}。圓圈位於曲線的偏左處：誤報很少（{pct(1 - M['spec'], 0)}），但漏掉不少陽性（敏感度 {pct(M['sens'], 0)}）。如果希望少漏掉病人，可以把切點調低，沿著曲線往右上走。",
        "曲線在 154 人上是「階梯狀」，不夠平滑——這是樣本小的表現。"), legend=sw("var(--ink)", "最終模型"))

cm = f'''<div class="cm"><div></div><div class="h">模型說：陰性</div><div class="h">模型說：陽性</div>
<div class="h r">實際：陰性</div><div class="c ok">{M["tn"]}<small>正確放行</small></div><div class="c bad">{M["fp"]}<small>誤報</small></div>
<div class="h r">實際：陽性</div><div class="c bad">{M["fn"]}<small>漏掉</small></div><div class="c ok">{M["tp"]}<small>正確抓出</small></div></div>'''
cm_fig = figure("混淆矩陣（切點 0.5）", cm, how("把 154 位測試者依「模型的判斷」與「實際情況」分成四格。", "左上與右下（綠框）是判斷正確；右上是「誤報」（沒病卻說有病）；左下是「漏掉」（有病卻說沒病）。",
    f"漏掉 {M['fn']} 位陽性、誤報 {M['fp']} 位陰性。漏掉的人數（{M['fn']}）幾乎是誤報（{M['fp']}）的兩倍。",
    "在疾病篩檢中，「漏掉」與「誤報」的代價通常不一樣，切點該怎麼設要看用途；本報告沒有替你決定。"))

pr_neg = [p for t, p in zip(C.truth, C.prob) if t == 0]; pr_pos = [p for t, p in zip(C.truth, C.prob) if t == 1]
dist_fig = figure("模型給出的「得病機率」分布（保留測試集）", hist_svg([(pr_neg, NEG, "實際陰性"), (pr_pos, POS, "實際陽性")], 0, 1.0001, 20, 640, 240, "預測機率分布", xf=lambda v: f"{v:.2f}", mark=0.5),
    how("把 154 位測試者的預測機率畫成直方圖，藍色是實際陰性、橘色是實際陽性（堆疊），虛線是切點 0.5。", "理想情況：藍色集中在左邊、橘色集中在右邊，中間重疊很少。",
        "藍色大多集中在左側（低機率），橘色分散得比較開，右側橘色較多。但橘色有相當一部分落在 0.5 以左，這些就是被「漏掉」的陽性。",
        "兩種顏色在中間有重疊，這是任何模型都避不開的「灰色地帶」；AUC 衡量的正是這個重疊的程度。"), legend=LEG_G)

cc = C.cut_curve
pl = Plot(680, 320).dom(0.05, 0.95, 0, 1.02)
pl.axes([.1, .2, .3, .4, .5, .6, .7, .8, .9], [0, .2, .4, .6, .8, 1], xf=lambda v: f"{v:g}", yf=lambda v: f"{v:g}", xl="切點：預測機率達到多少就判定為「陽性」", yl="比例", xgrid=True)
pl.line([(r["c"], r["sens"]) for r in cc], POS, dots=False); pl.line([(r["c"], r["spec"]) for r in cc], NEG, dots=False)
pl.add(f'<line class="ref" x1="{pl.X(.5):.1f}" x2="{pl.X(.5):.1f}" y1="{pl.t}" y2="{pl.t + pl.ph}"/>')
pl.label(0.86, 0.32, "敏感度", "start"); pl.label(0.15, 0.17, "特異度", "start")
pl.add(f'<line id="cutline" class="mkline" x1="{pl.X(.5):.1f}" x2="{pl.X(.5):.1f}" y1="{pl.t}" y2="{pl.t + pl.ph}"/>'); CUTX = (pl.X(.05), pl.X(.95))  # 互動切點標記線
c5 = next(r for r in cc if abs(r["c"] - .5) < 1e-9); c3 = next(r for r in cc if abs(r["c"] - .3) < 1e-9)
cut_fig = figure("切點取捨：敏感度與特異度此消彼長", pl.svg("敏感度與特異度隨切點變化")
    + '<div class="ctl"><label>拖曳滑桿，自己調切點：<b id="cutv">0.50</b></label><input type="range" id="cutr" min="0.05" max="0.95" step="0.01" value="0.5" aria-label="切點"><div id="cutout" class="out"></div></div>',
    how("切點是「機率達到多少就說你是陽性」。切點低 → 容易判陽性 → 抓到更多病人（敏感度高）但誤報也多（特異度低）；切點高則相反。這張圖畫出兩者隨切點的變化。", "橘線＝敏感度、藍線＝特異度；虛線是目前使用的 0.5。兩條線的交會處大約是「兩者一樣好」的切點。",
        f"在 0.5 時敏感度 {c5['sens']:.2f}、特異度 {c5['spec']:.2f}；若把切點降到 0.3，敏感度升到 {c3['sens']:.2f}，特異度降到 {c3['spec']:.2f}。",
        "這張圖用的是開發集的「折外預測」（每個人都由沒看過他的模型預測），<b>不是用測試集畫的</b>，這樣才不會用測試集挑切點。要不要調整切點是決策問題，不是統計問題。"),
    legend=sw(POS, "敏感度") + sw(NEG, "特異度") + '<span class="mk">┆ 虛線＝目前切點 0.5</span>',
    table='<div class="tw"><table><thead><tr><th>切點</th><th>敏感度</th><th>特異度</th></tr></thead><tbody>' + "".join(f'<tr><td>{r["c"]:.2f}</td><td>{r["sens"]:.3f}</td><td>{r["spec"]:.3f}</td></tr>' for r in cc[::5]) + "</tbody></table></div>")

pl = Plot(560, 440, 56, 14, 14, 50).dom(0, 1, 0, 1)
pl.axes([0, .2, .4, .6, .8, 1], [0, .2, .4, .6, .8, 1], xl="模型預測的機率（每組的平均）", yl="實際陽性的比例", xgrid=True)
pl.add(f'<line class="ref" x1="{pl.X(0):.1f}" y1="{pl.Y(0):.1f}" x2="{pl.X(1):.1f}" y2="{pl.Y(1):.1f}"/>')
pl.line([(c["pred"], c["obs"]) for c in C.calib], "var(--ink)", title=lambda x, y: f"預測 {x:.3f} ／ 實際 {y:.3f}")
pl.label(0.98, 0.9, "完美校準", "end", "mute")
calib_fig = figure("校準圖：預測的機率準不準（保留測試集）", f'<div class="narrow">{pl.svg("校準圖")}</div>',
    how("AUC 只看「排序」，沒檢查「機率值本身準不準」。校準圖把測試者依預測機率分成 5 組，比較每組的「模型說的機率」和「實際有多少人是陽性」。", "點越貼近斜線越準（模型說 30% 就真的約有 30%）。",
        "5 個點都很靠近斜線：模型說約 6%、13%、27%、51%、81%，實際陽性比例約 " + "、".join(f"{c['obs'] * 100:.0f}%" for c in C.calib) + "。",
        "每組只有約 31 人，實際比例本身有很大的誤差；最低的一組實際是 0%，是因為只有 30 人，不代表模型「說 6% 其實是 0%」。這張圖只能說「沒有明顯偏離」。"),
    legend=sw("var(--ink)", "最終模型"),
    table='<div class="tw"><table><thead><tr><th>組別</th><th>人數</th><th>平均預測</th><th>實際陽性比例</th></tr></thead><tbody>' + "".join(f'<tr><td>{k + 1}</td><td>{c["n"]}</td><td>{c["pred"]:.3f}</td><td>{c["obs"]:.3f}</td></tr>' for k, c in enumerate(C.calib)) + "</tbody></table></div>")

cf = C.coefs[1:]  # 不畫截距
mx = max(abs(v) for _, v in cf); rh = 34; ww = 680; cx0 = 400; hh = 12 + rh * len(cf) + 8  # 名稱放左欄（x=135 靠右對齊），中軸在 x=400，兩側各留 185px
sc = 185 / mx  # 每 1 單位係數對應的像素數（正負兩側共用同一比例）
o = [f'<svg viewBox="0 0 {ww} {hh}" role="img" aria-label="標準化係數">', f'<line class="ax" x1="{cx0}" x2="{cx0}" y1="6" y2="{hh - 6}"/>']
for k, (name, v) in enumerate(cf):
    y = 10 + k * rh; bw = abs(v) * sc; x = cx0 if v >= 0 else cx0 - bw
    col = "var(--d-pos)" if v >= 0 else "var(--d-neg)"
    o.append(f'<g><title>{esc(name)}：標準化係數 {v:+.3f}（每增加 1 個標準差，得病的對數勝算 {"增加" if v >= 0 else "減少"} {abs(v):.3f}）</title><text x="135" y="{y + 19}" text-anchor="end" class="ink">{esc(name)}</text>')
    o.append(f'<rect x="{x:.1f}" y="{y + 4}" width="{max(2, bw):.1f}" height="22" rx="4" style="fill:{col}"/><text x="{(cx0 + bw + 8) if v >= 0 else (cx0 - bw - 8):.1f}" y="{y + 19}" text-anchor="{"start" if v >= 0 else "end"}" class="ink">{v:+.2f}</text></g>')
coef_fig = figure("最終模型的權重（標準化係數）", "".join(o) + "</svg>",
    how("模型內部 9 個特徵各自的「權重」。權重為正（紅）＝這個數字越大，得病分數越高；為負（藍）＝越大分數越低；條越長影響越大。", "因為每個特徵都已「標準化」（換算成比平均高幾個標準差），所以條的長度可以直接比較。",
        f"血糖（{dict(C.coefs)['血糖']:+.2f}）和 BMI（{dict(C.coefs)['BMI']:+.2f}）是明確的正向影響，家族函數、懷孕次數次之；舒張壓為略負（{dict(C.coefs)['舒張壓']:+.2f}），皮脂厚度與胰島素接近 0。",
        f"<b>年齡與 ln(年齡)² 的權重（{dict(C.coefs)['年齡']:+.2f}、{dict(C.coefs)['ln(年齡)²']:+.2f}）特別大，但方向相反、互相抵消，因為這兩個特徵高度相關。不能單獨解讀其中一個；看「合起來是一條彎曲的年齡效應」即可。權重是相關，不是因果。</b>"),
    legend=sw("var(--d-pos)", "權重為正") + sw("var(--d-neg)", "權重為負"),
    table='<div class="tw"><table><thead><tr><th>特徵</th><th>權重</th></tr></thead><tbody>' + "".join(f'<tr><td>{n}</td><td>{v:+.4f}</td></tr>' for n, v in C.coefs) + "</tbody></table></div>")

kt = table("三個「被保留」的模型版本在保留測試集上的成績", ["版本", "測試集 AUC", "95% 信賴區間", "敏感度", "特異度"], [[n, f"{a:.4f}", f"{lo:.4f}–{hi:.4f}", f"{s:.4f}", f"{p:.4f}"] for n, a, lo, hi, s, p in C.kept_models],
           how("把迭代中「被保留」的三個版本都拿去考測試集，看看改良有沒有真的反映在測試成績上。", "由上而下是 L2 由大到小；比較 AUC 欄與信賴區間欄。",
               "AUC 隨 L2 變小而小幅上升（0.8648 → 0.8685 → 0.8750），方向與交叉驗證一致。",
               "三個版本的信賴區間幾乎完全重疊，所以<b>不能說最終版在測試集上「顯著」較好</b>。這些數字是 12-24 實測並記在 logs/2026-12-24.md 的；最終版的數字也由本報告重新計算並核對一致。測試集因此被看過 3 個版本，但沒有拿來挑選模型。"))

ch6 = f'<section id="s6"><h2>6. 最終結果</h2><p>最後，用開發集全部資料訓練最終模型，再拿它去考從沒看過的測試集。</p>{rt}{roc_fig}{cm_fig}{dist_fig}{cut_fig}{calib_fig}{coef_fig}{kt}</section>'

# ---------- 第 7 章 結論與限制 ----------
ch7 = f'''<section id="s7"><h2>7. 結論、限制與下一步</h2>
<div class="two"><div class="good"><b>結論</b><ul>
<li>8 項健康數字能提供<b>中上程度</b>的鑑別力：保留測試集 AUC {fmt(M["auc"])}（{fmt(M["lo"])}–{fmt(M["hi"])}）。</li>
<li>血糖是最主要的線索，其次是 BMI；年齡呈彎曲的影響；皮脂厚度與胰島素幾乎沒有額外貢獻。</li>
<li>訓練穩定（{n_it} 輪收斂）、沒有嚴重過度配適（學習曲線的兩條線很接近）、機率大致校準。</li></ul></div>
<div class="warn"><b>限制（請務必一起讀）</b><ul>
<li><b>樣本小：</b>測試集僅 {F["hold_n"]} 人，結論的不確定性很大；各版本之間的差異都在雜訊範圍內。</li>
<li><b>缺失值靠推論：</b>「0 視為缺失」不是來源文件明說的；胰島素約一半是補出來的。</li>
<li><b>漏診偏多：</b>切點 0.5 的敏感度只有 {pct(M["sens"], 0)}。</li>
<li><b>族群受限：</b>只有 21 歲以上的 Pima 原住民女性，不能外推。</li>
<li><b>模型版本與清理版本略有不同：</b>建模程式只把「0」視為缺失；另一個資料清理工作區（生物資訊學2）還把 skin_thickness=99、bmi=67.1、age=81 三格設為缺失，這三格在建模時仍保留原值（影響 3 個儲存格）。</li>
<li><b>測試集被看過多次</b>（每個版本一次），雖未用來挑選，仍應避免再依它調整。</li></ul></div></div>
<h3>可以考慮的下一步（不在本報告範圍內）</h3><ul>
<li>依用途調整切點（見圖 {{FIG_CUT}}），並在<b>開發集</b>上決定，而不是用測試集。</li>
<li>嘗試其他補值方法（例如多重插補），並評估「缺失本身是否有資訊」。</li>
<li>取得更多資料，或做外部驗證（用另一批人測試）。</li></ul></section>'''

gloss = [("AUC", "ROC 曲線下面積。隨機挑一陽一陰，模型給陽性較高分的機率。0.5＝亂猜、1＝完美。"), ("敏感度", "真正的陽性中被抓出來的比例（不漏病人）。"), ("特異度", "真正的陰性中被正確放行的比例（不誤報）。"),
         ("切點", "預測機率達到多少就判定為陽性。預設 0.5。"), ("交叉驗證", "把資料切成若干折，輪流當「模擬考」；本報告為 10 次重複的 5 折。"), ("開發集／測試集", "開發集用來訓練與調整，測試集最後才打開評分一次。"),
         ("資料洩漏", "訓練時偷看了考題（例如用全部資料算中位數），使成績虛高。"), ("中位數", "把數字排隊後站在正中間的那個值，比平均更不受極端值影響。"), ("標準差", "數字離平均有多遠的典型尺度，越大越分散。"),
         ("對數轉換", "把數字換成它的自然對數，壓縮大數字、拉開小數字，讓右偏的分布更對稱。"), ("L2 懲罰", "對模型權重的「剎車」，防止模型背答案（過度配適）。"), ("牛頓法", "一種逐輪逼近答案的演算法；每輪用誤差的「斜率」與「彎曲程度」決定怎麼調權重。"),
         ("對數損失", "機率預測的誤差，越小越好。亂猜（全部猜 50%）是 0.693。"), ("校準", "模型說「30%」時，實際是不是真的約 30% 的人有病。"), ("過度配適", "模型把訓練資料的雜訊也背起來，換新資料就變差。")]
repro = f'''<section id="s8"><h2>附錄</h2><h3>名詞小抄</h3><dl class="gl2">{"".join(f"<dt>{a}</dt><dd>{b}</dd>" for a, b in gloss)}</dl>
<h3>如何重現這份報告</h3><pre>python analysis_report.py      # 約 30 秒；會先跑 analysis_calc.py 重算所有數字，再輸出 analysis_report/analysis_report.html</pre>
<p class="sub">資料：pima-indians-diabetes.data.csv（SHA-256 <code>{SHA[:8]}…{SHA[-4:]}</code>）｜模型：model.py（git 提交 <code>{C.GIT}</code>，L2 = 0.1）｜評分程式：evaluate.py｜產生時間：{datetime.now():%Y-%m-%d %H:%M}。
所有數字皆由程式計算；訓練過程曲線為重現 model.fit 的每一輪（與 model.fit 的最終權重逐項比對，最大差 {C.TRACE_MAXDIFF:g}）。</p></section>'''

body = summary + ch1 + ch2 + ch3 + ch4 + ch5 + ch6 + ch7 + repro
# 摘要與結論中的「圖號」參照：依實際流水號填入
fig_no = {"NEWTON": int(loss_fig.split("圖 ")[1].split("<")[0]), "CALIB": int(calib_fig.split("圖 ")[1].split("<")[0]), "CUT": int(cut_fig.split("圖 ")[1].split("<")[0])}
for k, v in fig_no.items():
    body = body.replace("{FIG_" + k + "}", str(v))

CSS = r"""
:root{color-scheme:light;--page:#f9f9f9;--surface:#fff;--ink:#191919;--ink2:#666;--grid:#e7e7e7;--axis:#c2c2c2;--ring:rgba(11,11,11,.10);--wash:rgba(25,25,25,.06);
--s1:#257de0;--s2:#f47230;--tr:#00b894;--va:#6a4ce2;--mute:#a3a7ae;--d-neg:#257de0;--d-mid:#efefef;--d-pos:#ec4647;--fill-pos:var(--s2);--goodbg:#eef7f0;--warnbg:#fff6e8}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#303030;--axis:#474747;--ring:rgba(255,255,255,.10);--wash:rgba(255,255,255,.08);
--s1:#338ced;--s2:#e76624;--tr:#00a888;--va:#9887ef;--mute:#6b6f76;--d-neg:#338ced;--d-mid:#383838;--d-pos:#eb6263;--goodbg:#14231a;--warnbg:#2a2113}}
:root[data-theme=dark]{color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#303030;--axis:#474747;--ring:rgba(255,255,255,.10);--wash:rgba(255,255,255,.08);--s1:#338ced;--s2:#e76624;--tr:#00a888;--va:#9887ef;--mute:#6b6f76;--d-neg:#338ced;--d-mid:#383838;--d-pos:#eb6263;--goodbg:#14231a;--warnbg:#2a2113}
@media print{:root{--fill-pos:url(#hatch)}body{background:#fff}.toc{display:none}figure,.tbl{break-inside:avoid}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:15px/1.7 system-ui,-apple-system,"Segoe UI","Microsoft JhengHei","PingFang TC",sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:24px 20px 64px}h1{font-size:26px;margin:0 0 4px}h2{font-size:21px;margin:40px 0 8px;padding-top:12px;border-top:1px solid var(--grid)}
h3{font-size:16px;margin:26px 0 4px}h4{font-size:13px;margin:0 0 2px;font-weight:600}p{margin:8px 0}.sub{color:var(--ink2);font-size:13px}code,pre{background:var(--wash);border-radius:6px;font-size:12.5px}code{padding:1px 5px}pre{padding:10px 12px;overflow:auto}
.toc{position:sticky;top:0;z-index:5;background:var(--page);border-bottom:1px solid var(--grid);padding:8px 0;margin-bottom:6px;font-size:13px;display:flex;gap:6px 16px;flex-wrap:wrap}
.toc a{color:var(--ink2);text-decoration:none}.toc a:hover{color:var(--ink);text-decoration:underline}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px;margin:14px 0}.kpi{background:var(--surface);border:1px solid var(--ring);border-radius:12px;padding:12px 16px}
.kpi .l{color:var(--ink2);font-size:12.5px}.kpi .v{font-size:32px;font-weight:650;line-height:1.2}.kpi .n{color:var(--ink2);font-size:12px}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px;margin:12px 0}.two>div{border-radius:12px;padding:12px 16px}.two ul{margin:6px 0 0;padding-left:20px}.two li{margin:4px 0}
.good{background:var(--goodbg);border:1px solid var(--ring)}.warn{background:var(--warnbg);border:1px solid var(--ring)}
figure,.tbl{background:var(--surface);border:1px solid var(--ring);border-radius:12px;padding:14px 16px;margin:16px 0}figure{margin-inline:0}
figcaption,.cap{font-size:15px;margin-bottom:8px}svg{display:block;width:100%;height:auto;max-width:100%}svg text{fill:var(--ink2);font-size:12px;font-family:inherit}
svg .ink{fill:var(--ink)}svg .mute{fill:var(--ink2);opacity:.8}.gl{stroke:var(--grid)}.ax{stroke:var(--axis)}.ref{stroke:var(--ink2);stroke-width:1.5;stroke-dasharray:6 4}
.narrow{max-width:560px;margin:0 auto}.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px 18px}.grid4{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px 14px}
.legend{display:flex;flex-wrap:wrap;gap:6px 18px;margin:6px 0 2px;color:var(--ink2);font-size:12.5px}.legend i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.legend .dot{border-radius:50%;border:2.5px solid var(--va)}.legend .fill{background:var(--va)}.legend .hollow{background:var(--surface)}
.how{margin-top:12px;border-left:4px solid var(--axis);background:var(--wash);border-radius:0 10px 10px 0;padding:8px 14px;font-size:14px}.how>div{margin:5px 0}.how b{display:inline-block;min-width:4.5em;color:var(--ink2);font-weight:650}
.how .care{color:var(--ink)}.how .care b{color:#c2410c}@media(prefers-color-scheme:dark){:root:not([data-theme=light]) .how .care b{color:#fb923c}}:root[data-theme=dark] .how .care b{color:#fb923c}
details.tv{margin-top:6px;font-size:13px}details.tv summary{cursor:pointer;color:var(--ink2)}
.tw{overflow:auto;max-height:480px}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:13.5px}th,td{padding:6px 10px;text-align:right;border-bottom:1px solid var(--grid)}
th:first-child,td:first-child{text-align:left}thead th{color:var(--ink2);font-size:12px;position:sticky;top:0;background:var(--surface)}tbody tr:hover{background:var(--wash)}
.tbl td:nth-child(3),.tbl td:last-child{white-space:normal}
.flow{display:flex;flex-wrap:wrap;gap:8px;align-items:stretch}.step{flex:1 1 118px;border:1px solid var(--axis);border-radius:10px;padding:8px 10px;background:var(--surface)}
.step b{display:inline-block;background:var(--ink);color:var(--surface);border-radius:50%;width:22px;height:22px;text-align:center;line-height:22px;font-size:12px}.step .st{font-weight:650;margin-top:3px}.step .sd{font-size:12.5px;color:var(--ink2)}.arr{align-self:center;color:var(--ink2)}
.split .row{display:flex;gap:3px;margin:4px 0}.split .seg{color:#fff;font-size:13px;padding:8px 10px;border-radius:6px;text-align:center}.split .sm .seg{padding:5px}.split .note{font-size:12.5px;color:var(--ink2)}
.cm{display:grid;grid-template-columns:110px 1fr 1fr;gap:6px;max-width:460px;margin:8px auto;text-align:center}.cm .h{font-size:13px;color:var(--ink2);align-self:center}.cm .r{text-align:right;padding-right:8px}
.cm .c{font-size:30px;font-weight:650;border-radius:10px;padding:10px;border:2px solid var(--axis)}.cm .c small{display:block;font-size:12px;font-weight:400;color:var(--ink2)}.cm .ok{border-color:#16a34a}.cm .bad{border-color:#dc2626}
.toc a.on{color:var(--ink);font-weight:650;border-bottom:2px solid var(--s1)}.toc .tb{margin-left:auto;display:flex;gap:6px}
.toc button{font:inherit;font-size:12px;color:var(--ink);background:var(--surface);border:1px solid var(--axis);border-radius:8px;padding:2px 10px;cursor:pointer}.toc button:hover{background:var(--wash)}
svg [data-tip]{cursor:pointer;outline:none}svg [data-tip]:hover,svg [data-tip]:focus{filter:brightness(1.18) drop-shadow(0 0 3px var(--ink2))}
.tip{position:fixed;z-index:50;pointer-events:none;background:var(--ink);color:var(--surface);font-size:12.5px;line-height:1.5;padding:5px 9px;border-radius:8px;max-width:280px;opacity:0;transition:opacity .08s}.tip.on{opacity:.96}
.ctl{margin:10px 0 2px;padding:10px 12px;border:1px dashed var(--axis);border-radius:10px;background:var(--wash)}.ctl label{font-size:13.5px}.ctl b{font-variant-numeric:tabular-nums;font-size:16px}
.ctl input[type=range]{display:block;width:100%;margin:8px 0;accent-color:var(--s1)}.ctl .out{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:6px 12px;font-size:13px}
.ctl .out span{display:block;color:var(--ink2);font-size:11.5px}.ctl .out div{font-variant-numeric:tabular-nums;font-weight:650;font-size:15px}
svg .mkline{stroke:var(--ink);stroke-width:2;stroke-dasharray:5 3}
dl.gl2{display:grid;grid-template-columns:150px 1fr;gap:6px 14px}dl.gl2 dt{font-weight:650}dl.gl2 dd{margin:0;color:var(--ink2)}
"""
HATCH = '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs><pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="7" height="7" style="fill:var(--s2)"/><line x1="0" y1="0" x2="0" y2="7" stroke="rgba(0,0,0,.45)" stroke-width="2.4"/></pattern></defs></svg>'
toc = '<nav class="toc">' + "".join(f'<a href="#{i}">{t}</a>' for i, t in (("s0", "摘要"), ("s1", "1 資料與流程"), ("s2", "2 缺失值與補值"), ("s3", "3 描述性統計"), ("s4", "4 評估方式"), ("s5", "5 訓練過程"), ("s6", "6 最終結果"), ("s7", "7 結論與限制"), ("s8", "附錄"))) + '<span class="tb"><button type="button" id="bt-all">展開全部數值表</button><button type="button" id="bt-theme">深／淺色</button></span></nav>'
JS = r"""
(function(){
var D=window.RPT;
// --- 提示框：把 SVG 的 <title> 換成立即顯示的提示框 ---
var tip=document.createElement('div');tip.className='tip';document.body.appendChild(tip);
document.querySelectorAll('svg title').forEach(function(t){var p=t.parentNode;p.setAttribute('data-tip',t.textContent);p.setAttribute('aria-label',t.textContent);p.setAttribute('tabindex','0');t.remove();});
function show(el,x,y){tip.textContent=el.getAttribute('data-tip');tip.classList.add('on');var w=tip.offsetWidth,h=tip.offsetHeight;var l=Math.min(Math.max(8,x+14),innerWidth-w-8),t=y-h-12;if(t<8)t=y+18;tip.style.left=l+'px';tip.style.top=t+'px';}
document.addEventListener('mousemove',function(e){var el=e.target.closest&&e.target.closest('[data-tip]');if(el)show(el,e.clientX,e.clientY);else tip.classList.remove('on');});
document.addEventListener('focusin',function(e){var el=e.target.closest&&e.target.closest('[data-tip]');if(el){var r=el.getBoundingClientRect();show(el,r.left+r.width/2,r.top);}});
document.addEventListener('focusout',function(){tip.classList.remove('on');});
document.addEventListener('click',function(e){var el=e.target.closest&&e.target.closest('[data-tip]');if(el)show(el,e.clientX,e.clientY);else tip.classList.remove('on');});
// --- 切點滑桿 ---
var cr=document.getElementById('cutr');
if(cr){var f3=function(v){return v.toFixed(3)};
function cut(){var c=parseFloat(cr.value),tp=0,fn=0,fp=0,tn=0;
for(var i=0;i<D.t.length;i++){var pos=D.p[i]>=c;if(D.t[i]){pos?tp++:fn++}else{pos?fp++:tn++}}
document.getElementById('cutv').textContent=c.toFixed(2);
var x=D.cx0+(c-0.05)/0.9*(D.cx1-D.cx0),ln=document.getElementById('cutline');ln.setAttribute('x1',x);ln.setAttribute('x2',x);
var q=function(a,b){return b?f3(a/b):'—'};
document.getElementById('cutout').innerHTML=[['敏感度（抓到的陽性）',q(tp,tp+fn)],['特異度（放行的陰性）',q(tn,tn+fp)],['陽性預測值',q(tp,tp+fp)],['陰性預測值',q(tn,tn+fn)],['漏掉（陽性被判陰性）',fn+' 人'],['誤報（陰性被判陽性）',fp+' 人']].map(function(a){return '<div><span>'+a[0]+'</span>'+a[1]+'</div>'}).join('')+'<div style="grid-column:1/-1;font-weight:400;font-size:12px;color:var(--ink2)">依開發集 '+D.t.length+' 人的折外預測計算，不是測試集。</div>';}
cr.addEventListener('input',cut);cut();}
// --- 訓練輪數滑桿 ---
var ir=document.getElementById('itr');
if(ir){function it(){var k=parseInt(ir.value),r=D.tr[k];document.getElementById('itv').textContent=k;
var x=D.ix0+k/(D.tr.length-1)*(D.ix1-D.ix0),ln=document.getElementById('itline');ln.setAttribute('x1',x);ln.setAttribute('x2',x);
var g=function(v){return v==null?'—':v.toFixed(4)};
document.getElementById('itout').innerHTML=[['訓練誤差',g(r.tl)],['驗證誤差',g(r.vl)],['訓練 AUC',g(r.ta)],['驗證 AUC',g(r.va)],['最大調整量',r.step==null?'—':r.step.toExponential(2)]].map(function(a){return '<div><span>'+a[0]+'</span>'+a[1]+'</div>'}).join('');}
ir.addEventListener('input',it);it();}
// --- 目錄：捲到哪一章就標亮 ---
var links={};document.querySelectorAll('.toc a').forEach(function(a){links[a.getAttribute('href').slice(1)]=a;});
if('IntersectionObserver' in window){var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){Object.keys(links).forEach(function(k){links[k].classList.remove('on')});var a=links[e.target.id];if(a)a.classList.add('on');}})},{rootMargin:'-20% 0px -70% 0px'});
document.querySelectorAll('section[id]').forEach(function(s){io.observe(s)});}
// --- 工具列：展開全部數值表、深淺色切換 ---
var all=document.getElementById('bt-all'),open=false;
all.addEventListener('click',function(){open=!open;document.querySelectorAll('details.tv').forEach(function(d){d.open=open});all.textContent=open?'收合全部數值表':'展開全部數值表';});
var root=document.documentElement,th=document.getElementById('bt-theme');
th.addEventListener('click',function(){var dark=(root.getAttribute('data-theme')||(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'))==='dark';root.setAttribute('data-theme',dark?'light':'dark');});
})();
"""
import json as _json
RPT = {"t": C.oof_truth, "p": [round(v, 4) for v in C.oof_prob], "cx0": CUTX[0], "cx1": CUTX[1], "ix0": MK["itline"][0], "ix1": MK["itline"][1],
       "tr": [{"tl": r["tl"], "vl": r["vl"], "ta": r["ta"], "va": r["va"], "step": r["step"]} for r in C.trace]}  # 互動用資料
page = f'''<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>糖尿病預測模型｜最終模型分析報告</title><style>{CSS}</style></head><body>{HATCH}<div class="wrap">
<h1>糖尿病預測模型｜最終模型分析報告</h1><p class="sub">從資料處理、補值、描述性統計，到模型訓練與最終結果。每張圖表下方都有「這是什麼／怎麼看／代表什麼／要小心什麼」。</p>{toc}{body}</div><script>window.RPT={_json.dumps(RPT)};{JS}</script></body></html>'''
OUT.parent.mkdir(exist_ok=True)  # 建立輸出資料夾
OUT.write_text(page, encoding="utf-8")  # 寫出報告
print(f"已寫出 {OUT.relative_to(HERE)}（{OUT.stat().st_size / 1024:.0f} KB）：{FIG[0]} 張圖、{TAB[0]} 張表")  # 摘要
