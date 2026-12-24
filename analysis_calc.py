# -*- coding: utf-8 -*-
# 分析報告的「計算」部分：從原始資料與最終模型重算報告需要的所有數字（只用標準函式庫）
# 另有 analysis_report.py 負責把這些數字畫成圖、排成 HTML 報告。這樣分工是為了讓計算和排版各自好讀。
import math  # 對數、平方根
import random  # 隨機抽樣（學習曲線、bootstrap）
import statistics as st  # 平均、標準差、中位數
import subprocess  # 讀 git 版本資訊
import sys  # 設定輸出編碼
from pathlib import Path  # 路徑

sys.stdout.reconfigure(encoding="utf-8")  # 避免中文亂碼
HERE = Path(__file__).parent  # 本程式所在資料夾（專案根目錄）
sys.path.insert(0, str(HERE))  # 讓 import 找得到同資料夾的 evaluate.py、model.py

import evaluate as ev  # 固定的評分程式：提供資料、切分、AUC（匯入時不會自動跑交叉驗證）
import model  # 最終模型（只讀，不修改）

# ===== 第一步：基本資料 =====
X, y, DEV, HOLD = ev.X, ev.y, ev.DEV, ev.HOLDOUT  # 8 個預測變項、答案、開發集索引、保留集索引
LAB = ["懷孕次數", "血糖", "舒張壓", "皮脂厚度", "胰島素", "BMI", "家族函數", "年齡"]  # 中文名稱（順序同 model.NAMES）
ZERO_COLS = (1, 2, 3, 4, 5)  # 「0 視為缺失」的欄位編號（與 model.py 一致，屬推論）
RAW_SHA = None  # 原始檔 SHA-256，稍後填入


def valid(j, idx=None):  # 第 j 欄的「有效值」：血糖等五欄排除 0；其他欄全部保留
    idx = range(len(X)) if idx is None else idx  # 沒指定就用全部人
    return [X[i][j] for i in idx if not (j in ZERO_COLS and X[i][j] == 0)]  # 過濾掉被視為缺失的 0


def skew(a):  # 偏態：正值＝右偏（右邊有長尾巴）、接近 0＝大致對稱
    m = st.mean(a)  # 平均
    s2 = sum((v - m) ** 2 for v in a) / len(a)  # 二階動差（母體變異數）
    return (sum((v - m) ** 3 for v in a) / len(a)) / (s2 ** 1.5)  # 三階動差 ÷ 標準差的 3 次方


def pearson(a, b):  # 皮爾森相關係數
    ma, mb = st.mean(a), st.mean(b)  # 兩組平均
    sab = sum((p - ma) * (q - mb) for p, q in zip(a, b))  # 共變異（未除以 n）
    return sab / math.sqrt(sum((p - ma) ** 2 for p in a) * sum((q - mb) ** 2 for q in b))  # 除以兩者的離差平方和開根號


def quant(s, p):  # 分位數（線性內插，s 需已排序）
    i = (len(s) - 1) * p  # 位置
    lo, hi = math.floor(i), math.ceil(i)  # 上下相鄰
    return s[lo] + (s[hi] - s[lo]) * (i - lo)  # 內插


def logloss(truth, prob):  # 對數損失（交叉熵）：越小越好；預測越有把握又答錯，罰越重
    eps = 1e-12  # 避免 log(0)
    return -sum(t * math.log(max(eps, p)) + (1 - t) * math.log(max(eps, 1 - p)) for t, p in zip(truth, prob)) / len(truth)


# ===== 第二步：資料概況與 0 值（缺失）=====
facts = {  # 報告第 1 章要用的事實
    "n": len(X), "pos": sum(y), "neg": len(y) - sum(y),
    "dev_n": len(DEV), "dev_pos": sum(y[i] for i in DEV), "hold_n": len(HOLD), "hold_pos": sum(y[i] for i in HOLD),
    "dupes": len(X) - len({tuple(r) + (y[i],) for i, r in enumerate(X)}),  # 完全重複的列數
}
zero_tbl = []  # 每欄：0 的筆數、比例、開發集非 0 中位數
for j in range(8):  # 逐欄
    z = sum(X[i][j] == 0 for i in range(len(X)))  # 全部資料中 0 的筆數
    med = st.median([X[i][j] for i in DEV if X[i][j] != 0])  # 開發集非 0 的中位數（補值示意；實際訓練用各折訓練資料自己的中位數）
    zero_tbl.append({"name": LAB[j], "zeros": z, "pct": z / len(X) * 100, "is_missing": j in ZERO_COLS, "median": med})

# ===== 第三步：補值前後與取對數前後（示意：用開發集中位數補全部資料）=====
imp = {}  # 補值後的欄位
for j in ZERO_COLS:  # 五個欄位
    med = zero_tbl[j]["median"]  # 該欄中位數
    imp[j] = [med if X[i][j] == 0 else X[i][j] for i in range(len(X))]  # 0 換成中位數
log_cols = {}  # 取對數前後：胰島素(4)、家族函數(6)、年齡(7)
for j in (4, 6, 7):  # 三欄
    before = imp[j] if j in imp else [X[i][j] for i in range(len(X))]  # 取對數前（已補值）
    after = [math.log(v) for v in before]  # 取對數後
    log_cols[j] = {"before": before, "after": after, "skew_b": skew(before), "skew_a": skew(after)}  # 兩者的偏態

# ===== 第四步：描述性統計（0 視為缺失後）=====
desc = []  # 表格資料
for j in range(8):  # 逐欄
    a = sorted(valid(j))  # 全部有效值
    a0, a1 = valid(j, [i for i in range(len(X)) if y[i] == 0]), valid(j, [i for i in range(len(X)) if y[i] == 1])  # 兩組有效值
    desc.append({"name": LAB[j], "n": len(a), "miss": len(X) - len(a), "mean": st.mean(a), "sd": st.stdev(a), "min": a[0],
                 "q1": quant(a, .25), "med": quant(a, .5), "q3": quant(a, .75), "max": a[-1],
                 "m0": st.mean(a0), "m1": st.mean(a1), "v0": a0, "v1": a1})  # 含兩組的平均與原始值（畫箱形圖用）
corr = [[None] * 9 for _ in range(9)]  # 9×9 相關矩陣（8 變項 + outcome）
cols = list(range(8)) + [8]  # 編號 8 代表 outcome
for a_ in cols:  # 逐對
    for b_ in cols:
        pa, pb = [], []  # 成對的有效值
        for i in range(len(X)):  # 逐人
            va = y[i] if a_ == 8 else X[i][a_]  # 第一個變數的值
            vb = y[i] if b_ == 8 else X[i][b_]  # 第二個變數的值
            if (a_ in ZERO_COLS and va == 0) or (b_ in ZERO_COLS and vb == 0):  # 任一個被視為缺失就略過
                continue
            pa.append(va); pb.append(vb)
        corr[a_][b_] = (pearson(pa, pb) if a_ != b_ else 1.0, len(pa))  # (r, 成對 n)

# ===== 第五步：牛頓法訓練過程（重現 model.fit 的每一輪，並驗證與 model.fit 結果一致）=====
def trace_fit(Xt, yt, Xv, yv):  # 在訓練集 Xt 上訓練，每輪同時記錄訓練／驗證的損失與 AUC
    feats = model.make_preprocessor(Xt)  # 與 model.fit 相同的前處理（只用訓練資料）
    F = [feats(r) for r in Xt]  # 訓練特徵
    mean = [st.mean(c) for c in zip(*F)]  # 各特徵平均
    sd = [st.pstdev(c) or 1.0 for c in zip(*F)]  # 各特徵標準差

    def design(row):  # 與 model.fit 內的 design 完全相同
        return [1.0] + [(v - m) / s for v, m, s in zip(feats(row), mean, sd)]

    Z, Zv = [design(r) for r in Xt], [design(r) for r in Xv]  # 訓練與驗證的設計矩陣
    p = len(Z[0]); beta = [0.0] * p  # 參數個數與起始權重
    L2 = model.L2  # 目前模型的 L2

    def probs(M, b):  # 一群人的預測機率
        return [model.sigmoid(sum(bi * v for bi, v in zip(b, z))) for z in M]

    rows = []  # 每輪紀錄

    def record(it, b, step):  # 記錄第 it 輪結束時的狀態
        pt, pv = probs(Z, b), probs(Zv, b)
        rows.append({"it": it, "tl": logloss(yt, pt), "vl": logloss(yv, pv), "ta": ev.auc(yt, pt), "va": ev.auc(yv, pv),
                     "step": step, "beta": list(b), "pen": sum(v * v for v in b[1:]) * L2 / 2 / len(yt)})

    record(0, beta, None)  # 第 0 輪 = 起始（全部權重為 0）
    for it in range(1, 26):  # 與 model.fit 相同：最多 25 輪
        prob = probs(Z, beta)
        grad = [sum((yi - pi) * z[j] for z, yi, pi in zip(Z, yt, prob)) - (L2 * beta[j] if j else 0) for j in range(p)]
        W = [pi * (1 - pi) for pi in prob]
        H = [[0.0] * p for _ in range(p)]
        for j in range(p):
            wz = [w * z[j] for w, z in zip(W, Z)]
            for k in range(j, p):
                H[j][k] = H[k][j] = sum(a * z[k] for a, z in zip(wz, Z))
            if j:
                H[j][j] += L2
        step = model.solve(H, grad)  # 直接用 model.py 的 solve
        beta = [b + s for b, s in zip(beta, step)]
        mx = max(abs(s) for s in step)
        record(it, beta, mx)
        if mx < 1e-6:  # 收斂條件與 model.fit 相同
            break
    return rows, beta


folds0 = ev.stratified_folds(DEV, 5, 0)  # 開發集 5 折（種子 0）
val0 = folds0[0]  # 第 0 折當驗證
tr0 = [i for i in DEV if i not in set(val0)]  # 其餘 4 折當訓練
trace, beta_chk = trace_fit([X[i] for i in tr0], [y[i] for i in tr0], [X[i] for i in val0], [y[i] for i in val0])  # 訓練過程
pred_chk = model.fit([X[i] for i in tr0], [y[i] for i in tr0])  # 真正的 model.fit
TRACE_MAXDIFF = max(abs(a - b) for a, b in zip(beta_chk, pred_chk.beta))  # 我重現的權重與 model.fit 的差
assert TRACE_MAXDIFF < 1e-9, "重現的訓練過程必須與 model.fit 一致"  # 不一致就停止，不產生有誤的報告

# ===== 第六步：學習曲線（訓練資料量 vs 表現）=====
def learning_curve():
    fracs = [0.1, 0.2, 0.3, 0.5, 0.7, 1.0]  # 使用訓練折的比例
    out = []  # 每個比例的平均結果
    for f in fracs:
        ta, va, tl, vl = [], [], [], []  # 訓練／驗證 AUC 與 log loss
        for seed in range(5):  # 5 種切分
            rng = random.Random(1000 + seed)  # 抽樣用的固定種子
            for test in ev.stratified_folds(DEV, 5, seed):  # 5 折
                train = [i for i in DEV if i not in set(test)]  # 訓練折
                sub = train if f == 1.0 else rng.sample(train, int(len(train) * f))  # 隨機取一部分訓練資料
                if len({y[i] for i in sub}) < 2:  # 兩類都要有
                    continue
                pr = model.fit([X[i] for i in sub], [y[i] for i in sub])  # 用這一部分訓練
                pt, pv = pr([X[i] for i in sub]), pr([X[i] for i in test])  # 預測訓練與驗證
                ta.append(ev.auc([y[i] for i in sub], pt)); va.append(ev.auc([y[i] for i in test], pv))
                tl.append(logloss([y[i] for i in sub], pt)); vl.append(logloss([y[i] for i in test], pv))
        out.append({"frac": f, "n": int(len(DEV) * 0.8 * f), "ta": st.mean(ta), "va": st.mean(va), "tl": st.mean(tl), "vl": st.mean(vl), "k": len(ta)})
    return out


lcurve = learning_curve()  # 計算學習曲線

# ===== 第七步：L2 路徑（只用開發集的交叉驗證；額外診斷，不用於挑模型）=====
def l2_path():
    keep = model.L2  # 先記住目前的 L2
    res = []  # 結果
    for v in (0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0):  # 掃描的 L2 值
        model.L2 = v  # 暫時改成這個值（fit 會讀取模組裡的 L2）
        scores = ev.cross_validate()  # 10×5 折交叉驗證，共 50 個 AUC
        res.append({"l2": v, "auc": st.mean(scores)})  # 記錄平均 AUC
    model.L2 = keep  # 一定要還原
    return res


l2res = l2_path()  # 計算 L2 路徑
fold_auc = ev.cross_validate()  # 最終模型的 50 個折 AUC
assert model.L2 == 0.1, "L2 應已還原為 0.1"  # 保護

# ===== 第八步：最終模型在保留集上的結果 =====
final = model.fit([X[i] for i in DEV], [y[i] for i in DEV])  # 用整個開發集訓練最終模型
truth = [y[i] for i in HOLD]  # 保留集答案
prob = final([X[i] for i in HOLD])  # 保留集預測機率
H_AUC = ev.auc(truth, prob)  # 保留集 AUC
rng = random.Random(1)  # 與 final_eval.py 相同的 bootstrap 設定
boot = []  # 每次重抽的 AUC
for _ in range(2000):
    s = [rng.randrange(len(truth)) for _ in truth]
    if len({truth[i] for i in s}) == 2:
        boot.append(ev.auc([truth[i] for i in s], [prob[i] for i in s]))
boot.sort()
CI = (boot[int(0.025 * len(boot))], boot[int(0.975 * len(boot))])  # 95% 信賴區間
tp = sum(t == 1 and p >= 0.5 for t, p in zip(truth, prob)); fn = sum(t == 1 and p < 0.5 for t, p in zip(truth, prob))  # 切點 0.5 的分類
fp = sum(t == 0 and p >= 0.5 for t, p in zip(truth, prob)); tn = sum(t == 0 and p < 0.5 for t, p in zip(truth, prob))
metrics = {"auc": H_AUC, "lo": CI[0], "hi": CI[1], "tp": tp, "fn": fn, "fp": fp, "tn": tn,
           "sens": tp / (tp + fn), "spec": tn / (tn + fp), "ppv": tp / (tp + fp), "npv": tn / (tn + fn),
           "acc": (tp + tn) / len(truth), "base_acc": (fp + tn) / len(truth),
           "brier": sum((p - t) ** 2 for t, p in zip(truth, prob)) / len(truth), "logloss": logloss(truth, prob)}
assert abs(metrics["auc"] - 0.8750) < 5e-5 and abs(CI[0] - 0.8152) < 5e-5, "應與 final_eval.py 的輸出一致"  # 與先前跑出的數字核對


def roc_points(truth_, score_):  # ROC 曲線上的點：每個可能的切點對應 (1−特異度, 敏感度)
    P, N = sum(truth_), len(truth_) - sum(truth_)
    pts, tpc, fpc = [(0.0, 0.0)], 0, 0  # 從左下角出發
    order = sorted(range(len(score_)), key=lambda i: -score_[i])  # 分數由高到低
    i = 0
    while i < len(order):  # 同分的人一起處理
        j = i
        while j < len(order) and score_[order[j]] == score_[order[i]]:
            tpc += truth_[order[j]] == 1; fpc += truth_[order[j]] == 0; j += 1
        pts.append((fpc / N, tpc / P)); i = j
    return pts


roc = roc_points(truth, prob)  # 保留集 ROC

# 切點取捨曲線：用開發集的「折外預測」（每個人由沒看過他的模型預測），避免用保留集挑切點
oof_truth, oof_prob = [], []
for test in folds0:  # 種子 0 的 5 折
    train = [i for i in DEV if i not in set(test)]
    pr = model.fit([X[i] for i in train], [y[i] for i in train])
    oof_truth += [y[i] for i in test]; oof_prob += pr([X[i] for i in test])
cut_curve = []  # 每個切點的敏感度與特異度
for c in [k / 100 for k in range(5, 96, 1)]:
    a = sum(t == 1 and p >= c for t, p in zip(oof_truth, oof_prob)); b = sum(t == 1 and p < c for t, p in zip(oof_truth, oof_prob))
    d = sum(t == 0 and p < c for t, p in zip(oof_truth, oof_prob)); e = sum(t == 0 and p >= c for t, p in zip(oof_truth, oof_prob))
    cut_curve.append({"c": c, "sens": a / (a + b), "spec": d / (d + e)})

# 校準：保留集依預測機率由小到大分 5 組，比較「平均預測」與「實際陽性比例」
order = sorted(range(len(prob)), key=lambda i: prob[i])
calib = []
for g in range(5):
    idx = order[g * len(order) // 5:(g + 1) * len(order) // 5]
    calib.append({"n": len(idx), "pred": st.mean(prob[i] for i in idx), "obs": sum(truth[i] for i in idx) / len(idx)})

coef_names = ["截距"] + LAB + ["ln(年齡)²"]  # 係數名稱（順序同 predict.beta）
coefs = list(zip(coef_names, final.beta))  # (名稱, 標準化係數)

# ===== 第九步：迭代歷程與三個保留版本（來自紀錄檔）=====
def read_tsv():  # 讀 12-23 那次 autoresearch 的結果檔
    p = HERE / "autoresearch" / "loop-261223-1549" / "loop-results.tsv"
    rows = [l.split("\t") for l in p.read_text(encoding="utf-8").splitlines() if l and not l.startswith("#") and not l.startswith("iteration")]
    return [{"it": int(r[0]), "auc": float(r[3]), "status": r[7], "desc": r[8]} for r in rows]


history = read_tsv()  # 5 輪紀錄
kept_models = [("基準（L2 = 1）", 0.8648, 0.8027, 0.9206, 0.6667, 0.8700), ("第 1 輪（L2 = 0.3）", 0.8685, 0.8076, 0.9233, 0.6667, 0.8900),
               ("第 5 輪（L2 = 0.1，最終）", 0.8750, 0.8152, 0.9276, 0.6481, 0.9000)]  # 來源：logs/2026-12-24.md 的實測

try:  # 取目前的 git 版本，寫進報告方便追溯
    GIT = subprocess.run(["git", "log", "-1", "--format=%h", "--", "model.py"], capture_output=True, text=True, cwd=HERE).stdout.strip()
except Exception:
    GIT = "?"

if __name__ == "__main__":  # 直接執行本檔時，印出關鍵數字供檢查
    print("事實:", facts)
    print("重現訓練與 model.fit 的最大權重差:", TRACE_MAXDIFF, "｜牛頓法輪數:", len(trace) - 1)
    for r in trace: print(f"  輪{r['it']} 訓練loss={r['tl']:.4f} 驗證loss={r['vl']:.4f} 訓練AUC={r['ta']:.4f} 驗證AUC={r['va']:.4f} 步長={r['step']}")
    print("學習曲線:", [(round(r['frac'], 1), r['n'], round(r['ta'], 4), round(r['va'], 4)) for r in lcurve])
    print("L2 路徑:", [(r['l2'], round(r['auc'], 4)) for r in l2res])
    print("50 折 AUC 平均/SD:", round(st.mean(fold_auc), 6), round(st.stdev(fold_auc), 4))
    print("保留集:", {k: round(v, 4) if isinstance(v, float) else v for k, v in metrics.items()})
    print("偏態(前→後):", {LAB[j]: (round(v['skew_b'], 2), round(v['skew_a'], 2)) for j, v in log_cols.items()})
    print("校準:", [(c['n'], round(c['pred'], 3), round(c['obs'], 3)) for c in calib])
