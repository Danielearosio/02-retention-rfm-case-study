#!/usr/bin/env python3
"""Case study: perche' il fatturato di un e-commerce smette di crescere?

Legge i CSV in data/ (generati da generate_data.py), calcola le metriche chiave,
fa un test statistico sul cambio della soglia di spedizione gratuita e salva
grafici in figures/ e numeri in results/metrics.json.
"""
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BASE = Path(__file__).resolve().parent
DATA, FIG, RES = BASE / "data", BASE / "figures", BASE / "results"
CHANGE_DATE = pd.Timestamp("2025-11-01")            # soglia spedizione gratuita 29 -> 49 euro
BEFORE = (pd.Timestamp("2025-07-01"), pd.Timestamp("2025-09-30"))
AFTER = (pd.Timestamp("2025-11-01"), pd.Timestamp("2026-04-30"))
TEAL, INK, GREY, AMBER, LIGHT = "#0B6E69", "#14151A", "#8A8D96", "#C2410C", "#9CCBC5"


# ---------------------------------------------------------------- caricamento
def load():
    customers = pd.read_csv(DATA / "customers.csv", parse_dates=["signup_date"])
    orders = pd.read_csv(DATA / "orders.csv", parse_dates=["order_date"])
    items = pd.read_csv(DATA / "order_items.csv")
    # ricavo netto per ordine = somma(quantita' x prezzo) x (1 - sconto), spedizione esclusa
    items["gross"] = items["quantity"] * items["unit_price"]
    gross = items.groupby("order_id")["gross"].sum().rename("gross")
    orders = orders.merge(gross, on="order_id")
    orders["net_revenue"] = orders["gross"] * (1 - orders["discount_pct"] / 100)
    completed = orders[orders["status"] == "completed"].copy()
    return customers, orders, completed


def style_axes(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="y", color="#E3E3DC", linewidth=0.8)
    ax.set_axisbelow(True)


def wilson(k, n, z=1.96):
    """Intervallo di confidenza di Wilson al 95% per una proporzione."""
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return centre - half, centre + half


def two_proportion_test(k1, n1, k2, n2):
    """Test z a due code per la differenza tra due proporzioni (gruppo 2 - gruppo 1)."""
    p1, p2 = k1 / n1, k2 / n2
    pooled = (k1 + k2) / (n1 + n2)
    z = (p2 - p1) / math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    p_value = math.erfc(abs(z) / math.sqrt(2))
    se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    return {"diff": p2 - p1, "ci_low": p2 - p1 - 1.96 * se, "ci_high": p2 - p1 + 1.96 * se,
            "z": z, "p_value": p_value}


# ---------------------------------------------------------------- metriche
def monthly_metrics(completed):
    m = completed.groupby(completed["order_date"].dt.to_period("M")).agg(
        orders=("order_id", "count"), revenue=("net_revenue", "sum"))
    m["aov"] = m["revenue"] / m["orders"]
    m.index = m.index.to_timestamp()
    return m


def first_second_orders(completed):
    ranked = completed.sort_values(["order_date", "order_id"]).copy()
    ranked["rn"] = ranked.groupby("customer_id").cumcount() + 1
    first = ranked[ranked["rn"] == 1][["customer_id", "order_date"]].rename(columns={"order_date": "first_date"})
    second = ranked[ranked["rn"] == 2][["customer_id", "order_date"]].rename(columns={"order_date": "second_date"})
    out = first.merge(second, on="customer_id", how="left")
    out["repeat_60d"] = ((out["second_date"] - out["first_date"]).dt.days <= 60).astype(int)
    return out


def cohort_retention(completed, last_month, max_months=6):
    first_month = completed.groupby("customer_id")["order_date"].min().dt.to_period("M").rename("cohort")
    act = completed.merge(first_month, on="customer_id")
    act["month"] = act["order_date"].dt.to_period("M")
    act["k"] = (act["month"] - act["cohort"]).apply(lambda d: d.n)
    size = first_month.value_counts().sort_index()
    active = act.drop_duplicates(["customer_id", "k"]).groupby(["cohort", "k"]).size().unstack(fill_value=0)
    ret = active.div(size, axis=0) * 100
    ret = ret.reindex(columns=range(0, max_months + 1))
    # le celle che cadono dopo l'ultimo mese osservato non sono "zero": sono sconosciute
    for cohort in ret.index:
        for k in ret.columns:
            if cohort + k > last_month:
                ret.loc[cohort, k] = np.nan
    return ret, size


def rfm_segments(completed, snapshot):
    g = completed.groupby("customer_id").agg(last=("order_date", "max"), frequency=("order_id", "count"),
                                             monetary=("net_revenue", "sum"))
    g["recency_days"] = (snapshot - g["last"]).dt.days

    def segment(r):
        if r.recency_days > 180:
            return "Persi"
        if r.frequency >= 4 and r.recency_days <= 60:
            return "Champions"
        if r.frequency >= 2 and r.recency_days <= 90:
            return "Fedeli"
        if r.frequency == 1 and r.recency_days <= 60:
            return "Nuovi"
        if r.recency_days > 90:
            return "A rischio"
        return "Occasionali"

    g["segment"] = g.apply(segment, axis=1)
    out = g.groupby("segment").agg(customers=("monetary", "size"), revenue=("monetary", "sum"))
    out["customers_pct"] = 100 * out["customers"] / out["customers"].sum()
    out["revenue_pct"] = 100 * out["revenue"] / out["revenue"].sum()
    return out.reindex(["Champions", "Fedeli", "Nuovi", "Occasionali", "A rischio", "Persi"])


# ---------------------------------------------------------------- grafici
def plot_monthly(m):
    fig, axes = plt.subplots(3, 1, figsize=(10, 8.5), sharex=True)
    axes[0].bar(m.index, m["revenue"] / 1000, width=22, color=TEAL)
    axes[0].set_ylabel("Ricavo netto (migliaia di euro)")
    axes[1].plot(m.index, m["orders"], color=INK, marker="o", markersize=4)
    axes[1].set_ylabel("Ordini al mese")
    axes[2].plot(m.index, m["aov"], color=AMBER, marker="o", markersize=4)
    axes[2].set_ylabel("Valore medio ordine (euro)")
    for ax in axes:
        style_axes(ax)
        ax.axvline(CHANGE_DATE, color=GREY, linestyle="--", linewidth=1.2)
    top = m["revenue"].max() / 1000
    axes[0].set_ylim(0, top * 1.3)
    axes[0].text(CHANGE_DATE, top * 1.22, "  Nuova soglia di spedizione gratuita (da 29 a 49 euro)",
                 ha="left", va="center", fontsize=9, color=GREY)
    fig.suptitle("Il fatturato smette di crescere dopo il cambio di soglia: meno ordini, carrelli più grandi",
                 fontsize=12, fontweight="bold", x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(FIG / "01_andamento_mensile.png", dpi=150)
    plt.close(fig)


def plot_cohorts(ret):
    data = ret.drop(columns=[0])
    fig, ax = plt.subplots(figsize=(7.5, 9))
    im = ax.imshow(data.to_numpy(dtype=float), cmap="Greens", vmin=0, vmax=20, aspect="auto")
    ax.set_xticks(range(data.shape[1]), [f"+{k}" for k in data.columns])
    ax.set_yticks(range(data.shape[0]), [str(c) for c in data.index])
    ax.set_xlabel("Mesi dal primo ordine")
    ax.set_ylabel("Coorte (mese del primo ordine)")
    for i in range(data.shape[0]):
        for j in range(data.shape[1]):
            v = data.iat[i, j]
            if not np.isnan(v):
                ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=7.5,
                        color="white" if v > 12 else INK)
    fig.colorbar(im, ax=ax, label="% di clienti ancora attivi", shrink=0.6)
    ax.set_title("Retention per coorte: le coorti recenti tornano meno", fontsize=12, fontweight="bold", loc="left")
    fig.tight_layout()
    fig.savefig(FIG / "02_retention_coorti.png", dpi=150)
    plt.close(fig)


def plot_channels(by_channel):
    d = by_channel.sort_values("rate")
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.barh(d.index, d["rate"], color=[AMBER if c == "paid_social" else TEAL for c in d.index])
    ax.errorbar(d["rate"], d.index, xerr=[d["rate"] - d["low"], d["high"] - d["rate"]], fmt="none",
                ecolor=INK, capsize=3, linewidth=1)
    for y, (r, n) in enumerate(zip(d["rate"], d["customers"])):
        ax.text(d["high"].iloc[y] + 0.6, y, f"{r:.1f}%  (n={n})", va="center", fontsize=9)
    ax.set_xlabel("% di clienti con un secondo ordine entro 60 giorni (intervallo di confidenza 95%)")
    ax.set_xlim(0, d["high"].max() + 9)
    style_axes(ax)
    ax.grid(axis="y", visible=False)
    ax.set_title("Chi riacquista: il canale paid_social è il meno fedele", fontsize=12, fontweight="bold", loc="left")
    fig.tight_layout()
    fig.savefig(FIG / "03_riacquisto_per_canale.png", dpi=150)
    plt.close(fig)


def plot_repeat_trend(trend):
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.plot(trend.index, trend["rate"], color=TEAL, marker="o", markersize=4)
    ax.axvline(CHANGE_DATE, color=GREY, linestyle="--", linewidth=1.2)
    ax.annotate("Nuova soglia", (CHANGE_DATE, trend["rate"].max()), xytext=(6, 0), textcoords="offset points",
                color=GREY, fontsize=9, va="top")
    ax.set_ylabel("% secondo ordine entro 60 giorni")
    ax.set_xlabel("Mese del primo ordine")
    ax.set_ylim(0, None)
    style_axes(ax)
    ax.set_title("Riacquisto a 60 giorni, per mese del primo ordine", fontsize=12, fontweight="bold", loc="left")
    fig.tight_layout()
    fig.savefig(FIG / "04_riacquisto_nel_tempo.png", dpi=150)
    plt.close(fig)


def plot_rfm(rfm):
    x = np.arange(len(rfm))
    fig, ax = plt.subplots(figsize=(9, 4.5))
    ax.bar(x - 0.2, rfm["customers_pct"], width=0.4, color=LIGHT, label="% clienti")
    ax.bar(x + 0.2, rfm["revenue_pct"], width=0.4, color=TEAL, label="% ricavo storico")
    ax.set_xticks(x, rfm.index)
    ax.set_ylabel("%")
    ax.legend(frameon=False)
    style_axes(ax)
    ax.set_title("Segmenti RFM: pochi clienti fedeli, tanti clienti persi", fontsize=12, fontweight="bold", loc="left")
    fig.tight_layout()
    fig.savefig(FIG / "05_segmenti_rfm.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------- main
def main():
    FIG.mkdir(exist_ok=True)
    RES.mkdir(exist_ok=True)
    customers, orders, completed = load()
    last_date = orders["order_date"].max()
    last_month = last_date.to_period("M")

    monthly = monthly_metrics(completed)
    plot_monthly(monthly)

    retention, cohort_size = cohort_retention(completed, last_month)
    plot_cohorts(retention)

    fs = first_second_orders(completed).merge(customers[["customer_id", "acquisition_channel"]], on="customer_id")
    mature = fs[(last_date - fs["first_date"]).dt.days >= 60]

    # riacquisto a 60 giorni per canale (solo clienti con almeno 60 giorni di storia)
    g = mature.groupby("acquisition_channel")["repeat_60d"].agg(["sum", "count"])
    g["rate"] = 100 * g["sum"] / g["count"]
    g[["low", "high"]] = [[100 * v for v in wilson(k, n)] for k, n in zip(g["sum"], g["count"])]
    g = g.rename(columns={"count": "customers"})
    plot_channels(g)

    # solo mesi "completi": l'ultimo mese maturo avrebbe pochissimi clienti e un tasso poco affidabile
    cutoff = last_date - pd.Timedelta(days=60)
    trend = mature.groupby(mature["first_date"].dt.to_period("M"))["repeat_60d"].mean().mul(100).rename("rate").to_frame()
    trend = trend[[p.end_time.normalize() <= cutoff for p in trend.index]]
    trend.index = trend.index.to_timestamp()
    plot_repeat_trend(trend)

    rfm = rfm_segments(completed, last_date.normalize())
    plot_rfm(rfm)

    # prima / dopo il cambio di soglia, escludendo ottobre
    before = fs[(fs["first_date"] >= BEFORE[0]) & (fs["first_date"] <= BEFORE[1])]
    after = fs[(fs["first_date"] >= AFTER[0]) & (fs["first_date"] <= AFTER[1])]
    test = two_proportion_test(before["repeat_60d"].sum(), len(before), after["repeat_60d"].sum(), len(after))

    # controllo: il calo c'e' in tutti i canali o e' un effetto di composizione?
    by_ch = pd.DataFrame({
        "prima_%": 100 * before.groupby("acquisition_channel")["repeat_60d"].mean(),
        "dopo_%": 100 * after.groupby("acquisition_channel")["repeat_60d"].mean(),
    }).round(1)
    mix = pd.DataFrame({"prima_%": 100 * before["acquisition_channel"].value_counts(normalize=True),
                        "dopo_%": 100 * after["acquisition_channel"].value_counts(normalize=True)}).round(1)

    # valore medio ordine prima / dopo (6 mesi per parte)
    w_before = completed[(completed["order_date"] >= "2025-05-01") & (completed["order_date"] < "2025-11-01")]
    w_after = completed[(completed["order_date"] >= "2025-11-01") & (completed["order_date"] < "2026-05-01")]

    metrics = {
        "ordini_completati": int(len(completed)),
        "ricavo_totale_eur": round(float(completed["net_revenue"].sum()), 2),
        "riacquisto_60d_prima_pct": round(100 * before["repeat_60d"].mean(), 1),
        "riacquisto_60d_dopo_pct": round(100 * after["repeat_60d"].mean(), 1),
        "clienti_prima": int(len(before)),
        "clienti_dopo": int(len(after)),
        "differenza_punti_percentuali": round(100 * test["diff"], 1),
        "intervallo_conf_95_pp": [round(100 * test["ci_low"], 1), round(100 * test["ci_high"], 1)],
        "z": round(test["z"], 2),
        "p_value": float(f"{test['p_value']:.2e}"),
        "valore_medio_ordine_prima_eur": round(float(w_before["net_revenue"].mean()), 2),
        "valore_medio_ordine_dopo_eur": round(float(w_after["net_revenue"].mean()), 2),
    }
    (RES / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    monthly.round(2).to_csv(RES / "monthly_metrics.csv")
    rfm.round(1).to_csv(RES / "rfm_segments.csv")
    g.round(1).to_csv(RES / "repeat_60d_by_channel.csv")

    pd.set_option("display.width", 160)
    print("\n== Metriche principali ==")
    print(json.dumps(metrics, indent=2, ensure_ascii=False))
    print("\n== Riacquisto a 60 giorni per canale ==")
    print(g.round(1).to_string())
    print("\n== Prima / dopo per canale (riacquisto a 60 giorni, %) ==")
    print(by_ch.to_string())
    print("\n== Composizione dei canali tra i nuovi clienti (%) ==")
    print(mix.to_string())
    print("\n== Segmenti RFM ==")
    print(rfm.round(1).to_string())
    ok = retention.loc[retention.index <= pd.Period("2025-10")]
    new = retention.loc[(retention.index >= pd.Period("2025-11")) & (retention.index <= pd.Period("2025-12"))]
    w = lambda r: (r.mul(cohort_size.reindex(r.index), axis=0).sum() / cohort_size.reindex(r.index).sum()).round(1)
    print("\n== Retention media per mesi dal primo ordine ==")
    print("coorti lug 2024 - ott 2025:", w(ok).to_dict())
    print("coorti nov - dic 2025:     ", w(new).to_dict())
    print(f"\nGrafici salvati in {FIG}")


if __name__ == "__main__":
    main()
