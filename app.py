import io
import json
import urllib.parse
from datetime import datetime, timedelta, timezone

import gspread
import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import pandas as pd
import plotly.express as px
import streamlit as st
from google.oauth2.service_account import Credentials

# --- KONFIGURASI HALAMAN (FULL WIDTH, TANPA SIDEBAR) ---
st.set_page_config(
    page_title="BC HD Monitoring - NOP Pangkalan Bun",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
        [data-testid="stSidebar"], [data-testid="collapsedControl"] {
            display: none !important;
        }
        .block-container {
            padding-top: 1.1rem;
            padding-bottom: 2rem;
            max-width: 1420px;
        }
        .kpi-card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 10px;
            padding: 14px 16px;
            text-align: center;
            box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
        }
        .kpi-val {
            font-size: 30px;
            font-weight: 800;
            line-height: 1.1;
            margin-bottom: 4px;
        }
        .kpi-lbl {
            font-size: 12px;
            font-weight: 700;
            color: #475569;
            letter-spacing: 0.4px;
            text-transform: uppercase;
        }
        .capture-banner {
            background: linear-gradient(90deg, #0f172a 0%, #1e3a8a 100%);
            color: white;
            padding: 16px 22px;
            border-radius: 10px;
            margin-bottom: 14px;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

WIB = timezone(timedelta(hours=7))
DEFAULT_SPREADSHEET_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1m0oYfAL5J8pqw5tLZApxaq0p_d50_lqVDZY_kGlrqFI/edit"
)

ORDERED_ACTIVE_COLS = [
    "Update_Timestamp", "Update_Date", "Area", "Site_ID", "Site_Name",
    "Sub_Cluster", "PIC_FME", "PIC_Wali_L1", "HP_PIC", "Service_Status",
    "Down_Time", "Duration_Hours", "Status_Ticket", "Priority",
    "Priority_Site_Category", "Site_Class", "Main_Power", "Main_Transport",
    "SD_Alarms", "CD_Alarms_All", "CD_Cell_Count", "Enva_Alarms",
    "All_Alarms_Combined", "RCA", "Detail_Problem", "HD_User",
]

ORDERED_HIST_COLS = [
    "Incident_ID", "Date_Log", "Area", "Site_ID", "Site_Name",
    "Sub_Cluster", "PIC_FME", "Service_Status", "Priority",
    "Priority_Site_Category", "Down_Time", "Up_Time", "Duration_Hours",
    "Status_Ticket", "All_Alarms_Combined", "RCA", "Detail_Problem",
    "Last_Updated_At", "HD_User",
]

ORDERED_SNAP_COLS = [
    "Snapshot_ID", "Update_Timestamp", "Update_Date", "Update_Hour",
    "HD_User", "Area", "Total_Site_Down", "Total_Cell_Down",
    "Total_Enva_Only", "P1_Down", "P2_Down", "P3_Down",
    "Duration_GT_12H", "Duration_LT_12H", "RCA_Power",
    "RCA_Transmission", "RCA_Radio", "RCA_3rdParty", "RCA_Others",
]

ORDERED_MASTER_COLS = [
    "Site_ID", "Site_Name", "Area", "Sub_Cluster", "FME_Name",
    "PIC_Wali_Site_L1", "HP_PIC_Wali_Site_L1", "Site_Class", "Simpul",
    "BCP", "Priority_Site_Category", "Priority", "Main_Power",
    "Main_Transport", "Tower_Holder",
]


# --- KONEKSI GOOGLE SHEETS ---
@st.cache_resource(ttl=300)
def connect_gsheet():
    try:
        creds_dict = None
        if "gcp_json" in st.secrets:
            creds_dict = json.loads(st.secrets["gcp_json"], strict=False)
        elif "gcp_service_account" in st.secrets:
            creds_dict = dict(st.secrets["gcp_service_account"])
        elif "service_account" in st.secrets:
            creds_dict = dict(st.secrets["service_account"])
        else:
            return None, "Secrets `gcp_json` belum dipasang di Streamlit Cloud."

        if "private_key" in creds_dict:
            creds_dict["private_key"] = creds_dict["private_key"].replace("\\n", "\n")

        scopes = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive",
        ]
        creds = Credentials.from_service_account_info(creds_dict, scopes=scopes)
        client = gspread.authorize(creds)

        url = DEFAULT_SPREADSHEET_URL
        if "spreadsheet_url" in st.secrets:
            url = st.secrets["spreadsheet_url"]
        elif "gsheets" in st.secrets and "spreadsheet_url" in st.secrets["gsheets"]:
            url = st.secrets["gsheets"]["spreadsheet_url"]

        sh = client.open_by_url(url)
        return sh, None
    except Exception as e:
        return None, str(e)


def read_tab(sh, tab_name):
    if sh is None:
        return pd.DataFrame()
    try:
        ws = sh.worksheet(tab_name)
        data = ws.get_all_records()
        return pd.DataFrame(data)
    except Exception:
        return pd.DataFrame()


def write_tab_overwrite(sh, tab_name, df, ordered_cols=None):
    ws = sh.worksheet(tab_name)
    out = df.copy()
    if ordered_cols:
        for c in ordered_cols:
            if c not in out.columns:
                out[c] = ""
        out = out[ordered_cols]
    ws.clear()
    df_clean = out.fillna("").astype(str)
    ws.update([df_clean.columns.tolist()] + df_clean.values.tolist())


def append_tab_rows(sh, tab_name, df, ordered_cols=None):
    ws = sh.worksheet(tab_name)
    out = df.copy()
    if ordered_cols:
        for c in ordered_cols:
            if c not in out.columns:
                out[c] = ""
        out = out[ordered_cols]
    df_clean = out.fillna("").astype(str)
    ws.append_rows(df_clean.values.tolist(), value_input_option="USER_ENTERED")


# --- PARSER MASTER DATA & KORELASI ALARM ---
def parse_master_excel(uploaded_file):
    xls = pd.ExcelFile(uploaded_file)
    frames = []
    for sheet_name, area_lbl in [
        ("Master Data Kotawaringin", "KOTAWARINGIN RAYA"),
        ("Master Data Ketapang", "KETAPANG"),
    ]:
        if sheet_name in xls.sheet_names:
            d = pd.read_excel(xls, sheet_name=sheet_name, header=1)
            d["Area"] = area_lbl
            frames.append(d)

    if not frames:
        return pd.DataFrame()

    m_all = pd.concat(frames, ignore_index=True).rename(
        columns={
            "Site ID": "Site_ID",
            "Site Name": "Site_Name",
            "Sub Cluster": "Sub_Cluster",
            "FME Name": "FME_Name",
            "PIC Wali Site L1": "PIC_Wali_Site_L1",
            "HP PIC Wali Site L1": "HP_PIC_Wali_Site_L1",
            "Site Class": "Site_Class",
            "Priority Site Category": "Priority_Site_Category",
            "Main Power": "Main_Power",
            "Main Transport": "Main_Transport",
            "Tower Holder": "Tower_Holder",
        }
    )
    for c in ORDERED_MASTER_COLS:
        if c not in m_all.columns:
            m_all[c] = ""
    m_all["Site_ID"] = m_all["Site_ID"].astype(str).str.strip()
    m_all["Site_Name"] = m_all["Site_Name"].astype(str).str.replace("\t", " ", regex=False).str.strip()
    m_all["HP_PIC_Wali_Site_L1"] = (
        m_all["HP_PIC_Wali_Site_L1"].astype(str).str.replace(".0", "", regex=False).str.strip()
    )
    return m_all[ORDERED_MASTER_COLS].dropna(subset=["Site_ID"]).drop_duplicates("Site_ID")


def detect_file_meta(filename: str):
    name = filename.lower()
    area = "KETAPANG" if "ketapang" in name else "KOTAWARINGIN RAYA"
    if "site down" in name or "sitedown" in name:
        cat = "Site Down"
    elif "celldown" in name or "cell down" in name:
        cat = "Cell Down"
    elif "enva" in name:
        cat = "Enva"
    else:
        cat = "Unknown"
    return area, cat


def correlate_alarms(uploaded_files, master_df, prev_active_df, hd_user):
    sd_list, cd_list, ev_list = [], [], []
    base_cols = ["Site ID", "First Occurred On", "Alarm Source", "Alarm Name", "Area_File"]

    for f in uploaded_files:
        area, cat = detect_file_meta(f.name)
        df = pd.read_excel(f)
        if "Site ID" not in df.columns:
            continue
        df["Site ID"] = df["Site ID"].astype(str).str.strip()
        df["First Occurred On"] = pd.to_datetime(df["First Occurred On"], errors="coerce")
        df["Area_File"] = area
        if cat == "Site Down":
            sd_list.append(df)
        elif cat == "Cell Down":
            cd_list.append(df)
        elif cat == "Enva":
            ev_list.append(df)

    sd = pd.concat(sd_list, ignore_index=True) if sd_list else pd.DataFrame(columns=base_cols)
    cd = pd.concat(cd_list, ignore_index=True) if cd_list else pd.DataFrame(columns=base_cols)
    ev = pd.concat(ev_list, ignore_index=True) if ev_list else pd.DataFrame(columns=base_cols)

    now_wib = datetime.now(WIB).replace(tzinfo=None)
    update_ts = now_wib.strftime("%Y-%m-%d %H:%M:%S")
    update_date = now_wib.strftime("%Y-%m-%d")

    all_sites = sorted(set(sd["Site ID"]) | set(cd["Site ID"]) | set(ev["Site ID"]))
    prev_map = {}
    if not prev_active_df.empty and "Site_ID" in prev_active_df.columns:
        prev_map = (
            prev_active_df.drop_duplicates("Site_ID")
            .set_index("Site_ID")[["RCA", "Detail_Problem"]]
            .to_dict("index")
        )

    rows = []
    for sid in all_sites:
        s_sd = sd[sd["Site ID"] == sid]
        s_cd = cd[cd["Site ID"] == sid]
        s_ev = ev[ev["Site ID"] == sid]

        if len(s_sd) > 0:
            service = "Site Down"
            down_time = s_sd["First Occurred On"].min()
            area_file = s_sd["Area_File"].iloc[0]
        elif len(s_cd) > 0:
            service = "Cell Down"
            down_time = s_cd["First Occurred On"].min()
            area_file = s_cd["Area_File"].iloc[0]
        else:
            service = "Enva Only"
            down_time = s_ev["First Occurred On"].min()
            area_file = s_ev["Area_File"].iloc[0]

        dur_hrs = round((now_wib - down_time).total_seconds() / 3600.0, 2) if pd.notna(down_time) else 0.0
        sd_alarms = "; ".join(sorted(s_sd["Alarm Name"].dropna().unique()))
        # Cell Down: tampilkan SEMUA alarm dalam 1 site beserta jumlah cell
        cd_alarms = (
            "; ".join([f"{k} ({v}x)" for k, v in s_cd.groupby("Alarm Name").size().to_dict().items()])
            if len(s_cd) > 0
            else ""
        )
        ev_alarms = "; ".join(sorted(s_ev["Alarm Name"].dropna().unique()))

        parts = []
        if sd_alarms:
            parts.append(f"[SD] {sd_alarms}")
        if cd_alarms:
            parts.append(f"[CD] {cd_alarms}")
        if ev_alarms:
            parts.append(f"[ENVA] {ev_alarms}")
        all_combined = " | ".join(parts)

        prev_rec = prev_map.get(sid, {})
        auto_rca = "Power" if ev_alarms else ("Radio" if service == "Cell Down" else "Cek Power/Trans")
        prev_rca = str(prev_rec.get("RCA", "")).strip()
        rca = prev_rca if prev_rca not in ["", "-", "None", "nan"] else auto_rca
        detail = str(prev_rec.get("Detail_Problem", "")).strip()
        if detail in ["None", "nan", "-"]:
            detail = ""

        rows.append(
            {
                "Update_Timestamp": update_ts,
                "Update_Date": update_date,
                "Area": area_file,
                "Site_ID": sid,
                "Service_Status": service,
                "Down_Time": down_time.strftime("%Y-%m-%d %H:%M:%S") if pd.notna(down_time) else "",
                "Duration_Hours": dur_hrs,
                "Status_Ticket": "OPEN",
                "SD_Alarms": sd_alarms or "-",
                "CD_Alarms_All": cd_alarms or "-",
                "CD_Cell_Count": len(s_cd),
                "Enva_Alarms": ev_alarms or "-",
                "All_Alarms_Combined": all_combined,
                "RCA": rca,
                "Detail_Problem": detail,
                "HD_User": hd_user,
            }
        )

    res = pd.DataFrame(rows)
    if res.empty:
        return res, update_ts, update_date

    if not master_df.empty and "Site_ID" in master_df.columns:
        m = master_df.copy()
        m["Site_ID"] = m["Site_ID"].astype(str).str.strip()
        m_cols = [
            "Site_ID", "Site_Name", "Area", "Sub_Cluster", "FME_Name",
            "PIC_Wali_Site_L1", "HP_PIC_Wali_Site_L1", "Priority",
            "Priority_Site_Category", "Site_Class", "Main_Power", "Main_Transport",
        ]
        avail = [c for c in m_cols if c in m.columns]
        m_sub = m[avail].drop_duplicates("Site_ID").rename(columns={"Area": "Area_Master"})
        res = res.merge(m_sub, on="Site_ID", how="left")
        if "Area_Master" in res.columns:
            res["Area"] = res["Area_Master"].where(
                res["Area_Master"].notna() & (res["Area_Master"].astype(str).str.strip() != ""),
                res["Area"],
            )
            res.drop(columns=["Area_Master"], inplace=True)

        res.rename(
            columns={
                "FME_Name": "PIC_FME",
                "PIC_Wali_Site_L1": "PIC_Wali_L1",
                "HP_PIC_Wali_Site_L1": "HP_PIC",
            },
            inplace=True,
        )

    for col in [
        "Site_Name", "Sub_Cluster", "PIC_FME", "PIC_Wali_L1", "HP_PIC",
        "Priority", "Priority_Site_Category", "Site_Class", "Main_Power", "Main_Transport",
    ]:
        if col not in res.columns:
            res[col] = "UNMAPPED"
        res[col] = res[col].fillna("UNMAPPED").replace("", "UNMAPPED")

    return res[ORDERED_ACTIVE_COLS], update_ts, update_date


# --- GENERATOR PNG SIAP CAPTURE & KIRIM WA ---
def generate_capture_png(df_in, update_ts, hd_user):
    fig = plt.figure(figsize=(14, 8.6), dpi=180, facecolor="#F8FAFC")

    ax_hdr = fig.add_axes([0.02, 0.88, 0.96, 0.10])
    ax_hdr.axis("off")
    ax_hdr.add_patch(
        patches.FancyBboxPatch((0, 0), 1, 1, boxstyle="round,pad=0.02", facecolor="#0F172A", edgecolor="none")
    )
    ax_hdr.text(
        0.02, 0.62, "NETWORK MONITORING SUMMARY — NOP PANGKALAN BUN",
        color="white", fontsize=16, fontweight="bold", va="center",
    )
    ax_hdr.text(
        0.02, 0.24,
        f"Update: {update_ts} WIB   |   Petugas HD: {hd_user}   |   Kotawaringin Raya & Ketapang",
        color="#CBD5E1", fontsize=10.5, va="center",
    )

    sd_cd = df_in[df_in["Service_Status"].isin(["Site Down", "Cell Down"])]
    dur_num = pd.to_numeric(sd_cd["Duration_Hours"], errors="coerce").fillna(0)
    kpis = [
        ("SITE DOWN", len(df_in[df_in["Service_Status"] == "Site Down"]), "#DC2626"),
        ("PURE CELL DOWN", len(df_in[df_in["Service_Status"] == "Cell Down"]), "#D97706"),
        ("ENVA ONLY", len(df_in[df_in["Service_Status"] == "Enva Only"]), "#2563EB"),
        ("PRIORITY P1 (SD+CD)", len(sd_cd[sd_cd["Priority"] == "P1"]), "#991B1B"),
        ("DURASI > 12 JAM", int((dur_num >= 12).sum()), "#7C3AED"),
    ]
    for i, (label, val, col) in enumerate(kpis):
        ax_k = fig.add_axes([0.02 + i * 0.194, 0.74, 0.184, 0.11])
        ax_k.axis("off")
        ax_k.add_patch(
            patches.FancyBboxPatch(
                (0, 0), 1, 1, boxstyle="round,pad=0.03",
                facecolor="white", edgecolor="#E2E8F0", linewidth=1.2,
            )
        )
        ax_k.add_patch(patches.Rectangle((0, 0.85), 1, 0.15, facecolor=col, edgecolor="none"))
        ax_k.text(0.5, 0.50, str(val), color=col, fontsize=22, fontweight="bold", ha="center", va="center")
        ax_k.text(0.5, 0.16, label, color="#475569", fontsize=8.5, fontweight="bold", ha="center", va="center")

    for idx, area_name in enumerate(["KOTAWARINGIN RAYA", "KETAPANG"]):
        sub = df_in[df_in["Area"] == area_name]
        sub_active = sub[sub["Service_Status"].isin(["Site Down", "Cell Down"])]
        x0 = 0.02 if idx == 0 else 0.51

        ax_t = fig.add_axes([x0, 0.12, 0.47, 0.57])
        ax_t.axis("off")
        sd_a = len(sub[sub["Service_Status"] == "Site Down"])
        cd_a = len(sub[sub["Service_Status"] == "Cell Down"])
        ev_a = len(sub[sub["Service_Status"] == "Enva Only"])
        ax_t.set_title(
            f"{area_name}   (SD: {sd_a} | CD: {cd_a} | Enva: {ev_a})",
            fontsize=11.5, fontweight="bold", color="#0F172A", loc="left", pad=8,
        )

        clusters = sorted(sub_active["Sub_Cluster"].astype(str).unique())
        tdata = []
        for sc in clusters:
            sc_df = sub_active[sub_active["Sub_Cluster"] == sc]
            d_sc = pd.to_numeric(sc_df["Duration_Hours"], errors="coerce").fillna(0)
            tdata.append([
                sc[:22],
                len(sc_df[sc_df["Priority"] == "P1"]),
                len(sc_df[sc_df["Priority"] == "P2"]),
                len(sc_df[sc_df["Priority"] == "P3"]),
                int((d_sc < 12).sum()),
                int((d_sc >= 12).sum()),
                len(sc_df),
            ])
        if not tdata:
            tdata = [["Tidak ada alarm aktif", 0, 0, 0, 0, 0, 0]]
        else:
            tdata.append([
                "TOTAL",
                sum(r[1] for r in tdata), sum(r[2] for r in tdata), sum(r[3] for r in tdata),
                sum(r[4] for r in tdata), sum(r[5] for r in tdata), sum(r[6] for r in tdata),
            ])

        tbl = ax_t.table(
            cellText=tdata,
            colLabels=["Sub Cluster", "P1", "P2", "P3", "<12J", ">12J", "Total"],
            colWidths=[0.38, 0.09, 0.09, 0.09, 0.11, 0.11, 0.11],
            loc="upper center",
            cellLoc="center",
        )
        tbl.auto_set_font_size(False)
        tbl.set_fontsize(9)
        tbl.scale(1, 1.48)
        for (row, col), cell in tbl.get_celld().items():
            cell.set_edgecolor("#CBD5E1")
            if row == 0:
                cell.set_facecolor("#1E3A8A")
                cell.set_text_props(color="white", fontweight="bold")
            elif row == len(tdata):
                cell.set_facecolor("#E2E8F0")
                cell.set_text_props(fontweight="bold", color="#0F172A")
            else:
                cell.set_facecolor("#FFFFFF" if row % 2 == 1 else "#F8FAFC")
                if col == 0:
                    cell.set_text_props(ha="left")
                if col == 1 and int(tdata[row - 1][1]) > 0:
                    cell.set_facecolor("#FEE2E2")
                    cell.set_text_props(color="#991B1B", fontweight="bold")

        ax_r = fig.add_axes([x0, 0.03, 0.47, 0.07])
        ax_r.axis("off")
        rca_counts = sub_active["RCA"].value_counts().to_dict()
        rca_txt = (
            "RCA (SD+CD):  " + "  |  ".join([f"{k}: {v}" for k, v in rca_counts.items()])
            if rca_counts
            else "RCA (SD+CD): -"
        )
        ax_r.text(
            0.0, 0.5, rca_txt, fontsize=9, fontweight="bold", color="#1E293B", va="center",
            bbox=dict(boxstyle="round,pad=0.45", facecolor="#EFF6FF", edgecolor="#BFDBFE"),
        )

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=180, facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


# --- GENERATOR TEKS BROADCAST WHATSAPP ---
def build_wa_broadcast(df, area_filter, service_filter, sub_cluster_filter, prio_filter, hd_user):
    sub = df.copy()
    if area_filter != "SEMUA AREA":
        sub = sub[sub["Area"] == area_filter]
    if service_filter != "SEMUA SERVICE":
        sub = sub[sub["Service_Status"] == service_filter]
    if sub_cluster_filter != "SEMUA SUB CLUSTER":
        sub = sub[sub["Sub_Cluster"] == sub_cluster_filter]
    if prio_filter != "SEMUA PRIORITY":
        sub = sub[sub["Priority"] == prio_filter]

    ts = sub["Update_Timestamp"].iloc[0] if not sub.empty else datetime.now(WIB).strftime("%Y-%m-%d %H:%M")
    sd_cnt = len(sub[sub["Service_Status"] == "Site Down"])
    cd_cnt = len(sub[sub["Service_Status"] == "Cell Down"])
    ev_cnt = len(sub[sub["Service_Status"] == "Enva Only"])
    sd_cd = sub[sub["Service_Status"].isin(["Site Down", "Cell Down"])]
    p1_cnt = len(sd_cd[sd_cd["Priority"] == "P1"])
    p2_cnt = len(sd_cd[sd_cd["Priority"] == "P2"])
    p3_cnt = len(sd_cd[sd_cd["Priority"] == "P3"])

    lines = [
        f"🚨 *NETWORK MONITORING UPDATE - {area_filter}* 🚨",
        f"⏰ Update : {ts} WIB | 👤 HD : {hd_user}",
        f"📊 *SUMMARY* : Site Down: *{sd_cnt}* | Cell Down: *{cd_cnt}* | Enva Only: *{ev_cnt}*",
        f"🎯 *PRIORITY (SD+CD)* : P1: *{p1_cnt}* | P2: *{p2_cnt}* | P3: *{p3_cnt}*",
        "",
    ]

    prio_rank = {"P1": 1, "P2": 2, "P3": 3, "UNMAPPED": 4}
    sub["p_rank"] = sub["Priority"].map(prio_rank).fillna(5)
    sub["dur_num"] = pd.to_numeric(sub["Duration_Hours"], errors="coerce").fillna(0)
    sub = sub.sort_values(["Service_Status", "p_rank", "dur_num"], ascending=[False, True, False])

    for svc in ["Site Down", "Cell Down", "Enva Only"]:
        grp = sub[sub["Service_Status"] == svc]
        if grp.empty:
            continue
        icon = "🔴" if svc == "Site Down" else ("🟡" if svc == "Cell Down" else "⚡")
        lines.append(f"{icon} *{svc.upper()} ({len(grp)} Site)*")
        for idx, (_, r) in enumerate(grp.iterrows(), 1):
            lines.append(
                f"{idx}. *{r['Site_ID']} - {r['Site_Name']}* ({r['Sub_Cluster']})\n"
                f"   • Cat: {r['Priority_Site_Category']} | Durasi: *{r['Duration_Hours']} Jam* (Down: {r['Down_Time']})\n"
                f"   • PIC: {r['PIC_FME']}\n"
                f"   • Alarm: {r['All_Alarms_Combined']}\n"
                f"   • RCA: *{r['RCA']}* | Remark: {r['Detail_Problem'] or '-'}"
            )
        lines.append("")
    return "\n".join(lines)


# ================= TOP BAR (TANPA SIDEBAR) =================
sh, conn_err = connect_gsheet()

top_l, top_hd, top_ref, top_stat = st.columns([3.0, 1.0, 1.0, 1.3])
with top_l:
    st.markdown("### 📡 Helpdesk Auto-Broadcast — NOP Pangkalan Bun")
with top_hd:
    hd_user = st.selectbox("Shift HD", ["HD 1", "HD 2", "HD 3", "HD 4"], label_visibility="collapsed")
with top_ref:
    if st.button("🔄 Refresh", use_container_width=True, help="Tarik data terbaru dari Google Sheets"):
        if sh is not None:
            st.session_state["master_df"] = read_tab(sh, "Master_Site")
            st.session_state["active_df"] = read_tab(sh, "Active_Monitoring")
            st.session_state.pop("draft_df", None)
            st.session_state.pop("last_file_sig", None)
            st.rerun()
with top_stat:
    if sh is not None:
        st.success("🟢 GSheets Aktif")
    else:
        st.warning("🟠 Mode Lokal")

if conn_err:
    with st.expander("⚠️ Status Koneksi Google Sheets (Klik untuk detail)", expanded=False):
        st.error(conn_err)
        st.caption(
            "Pastikan TOML `gcp_json` sudah di-Save di Streamlit Secrets dan Spreadsheet sudah di-Share sebagai Editor ke "
            "`bot-kinarya-analisis@streamlit-input-data.iam.gserviceaccount.com`."
        )

if "master_df" not in st.session_state:
    st.session_state["master_df"] = read_tab(sh, "Master_Site") if sh else pd.DataFrame()
if "active_df" not in st.session_state:
    st.session_state["active_df"] = read_tab(sh, "Active_Monitoring") if sh else pd.DataFrame()

master_df = st.session_state["master_df"]
prev_active_df = st.session_state["active_df"]

# ================= 4 TAB UTAMA =================
tab_up, tab_bc, tab_hist, tab_master = st.tabs([
    "1️⃣ Drop Alarm & Save",
    "2️⃣ Capture & Broadcast WA",
    "3️⃣ History Down/Up",
    "4️⃣ Master Data",
])

# ---------- TAB 1: DROP ALARM RUTIN, EDIT REMARK, SAVE ----------
with tab_up:
    st.markdown("**Drop berkala 6 file Excel alarm** *(Site Down, Cell Down, Enva — Pangkalan Bun & Ketapang)*:")
    files = st.file_uploader(
        "Drag & drop file Excel alarm terbaru di sini",
        type=["xlsx"],
        accept_multiple_files=True,
        label_visibility="collapsed",
    )

    if files:
        file_sig = tuple(sorted((f.name, f.size) for f in files))
        if st.session_state.get("last_file_sig") != file_sig:
            corr_df, upd_ts, upd_date = correlate_alarms(files, master_df, prev_active_df, hd_user)
            st.session_state["draft_df"] = corr_df
            st.session_state["upd_ts"] = upd_ts
            st.session_state["upd_date"] = upd_date
            st.session_state["last_file_sig"] = file_sig
            st.toast(f"Berhasil korelasi {len(corr_df)} site dari {len(files)} file alarm!", icon="✅")

    work_df = st.session_state.get("draft_df", prev_active_df)

    if work_df.empty:
        st.info("Belum ada data alarm aktif. Drop 6 file Excel alarm di atas (dan pastikan Master Data sudah ter-sync di tab 4️⃣).")
    else:
        c1, c2, c3, c4 = st.columns([1.2, 1.2, 1.3, 1.6])
        f_area = c1.selectbox("Filter Area", ["SEMUA", "KOTAWARINGIN RAYA", "KETAPANG"])
        f_svc = c2.selectbox("Filter Service", ["Site Down", "Cell Down", "Enva Only", "SEMUA"])
        f_prio = c3.selectbox("Filter Priority", ["SEMUA", "P1", "P2", "P3", "UNMAPPED"])
        search_q = c4.text_input("Cari Site ID / Sub Cluster", placeholder="Contoh: NIK004 / LAMANDAU")

        view_df = work_df.copy()
        if f_area != "SEMUA":
            view_df = view_df[view_df["Area"] == f_area]
        if f_svc != "SEMUA":
            view_df = view_df[view_df["Service_Status"] == f_svc]
        if f_prio != "SEMUA":
            view_df = view_df[view_df["Priority"] == f_prio]
        if search_q:
            q = search_q.upper().strip()
            view_df = view_df[
                view_df["Site_ID"].astype(str).str.upper().str.contains(q, na=False)
                | view_df["Sub_Cluster"].astype(str).str.upper().str.contains(q, na=False)
            ]

        show_cols = [
            "Area", "Site_ID", "Site_Name", "Sub_Cluster", "Service_Status",
            "Priority", "Priority_Site_Category", "Down_Time", "Duration_Hours",
            "PIC_FME", "All_Alarms_Combined", "RCA", "Detail_Problem",
        ]
        avail_show = [c for c in show_cols if c in view_df.columns]

        edited_df = st.data_editor(
            view_df[avail_show],
            use_container_width=True,
            height=430,
            num_rows="fixed",
            column_config={
                "RCA": st.column_config.SelectboxColumn(
                    "RCA",
                    options=["Power", "Transmission", "Radio", "3rd Party", "Others", "Cek Power/Trans"],
                    required=True,
                ),
                "Detail_Problem": st.column_config.TextColumn("Detail Problem (Remark HD)", width="large"),
                "All_Alarms_Combined": st.column_config.TextColumn("Semua Alarm (1 Site)", width="large"),
                "Duration_Hours": st.column_config.NumberColumn("Durasi (Jam)", format="%.2f"),
            },
            disabled=[c for c in avail_show if c not in ["RCA", "Detail_Problem"]],
            key="editor_alarm_main",
        )

        btn_col1, btn_col2 = st.columns([1.4, 2.6])
        with btn_col1:
            apply_local = st.button("✅ Terapkan Remark ke Preview WA", use_container_width=True)
        with btn_col2:
            save_gs = st.button(
                "💾 Save ke Google Sheets & Update History Down/Up",
                type="primary",
                use_container_width=True,
                disabled=(sh is None),
            )

        if apply_local or save_gs:
            full_df = work_df.copy()
            full_df["HD_User"] = hd_user
            full_df.set_index("Site_ID", inplace=True)
            ed_idx = edited_df.set_index("Site_ID")
            full_df.loc[ed_idx.index, ["RCA", "Detail_Problem"]] = ed_idx[["RCA", "Detail_Problem"]]
            full_df.reset_index(inplace=True)
            for col in ORDERED_ACTIVE_COLS:
                if col not in full_df.columns:
                    full_df[col] = ""
            full_df = full_df[ORDERED_ACTIVE_COLS]
            st.session_state["draft_df"] = full_df

            if apply_local:
                st.success("Remark diterapkan! Langsung buka tab **2️⃣ Capture & Broadcast WA**.")

            if save_gs and sh is not None:
                with st.spinner("Menyimpan ke Google Sheets..."):
                    write_tab_overwrite(sh, "Active_Monitoring", full_df, ORDERED_ACTIVE_COLS)

                    now_str = st.session_state.get("upd_ts", datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S"))
                    now_dt = st.session_state.get("upd_date", datetime.now(WIB).strftime("%Y-%m-%d"))

                    hist_rows = []
                    prev_ids = set(prev_active_df["Site_ID"]) if not prev_active_df.empty else set()
                    curr_ids = set(full_df["Site_ID"])
                    recovered_ids = prev_ids - curr_ids

                    # 1) Catat site yang baru UP (CLOSED / UP)
                    if recovered_ids and not prev_active_df.empty:
                        for _, r in prev_active_df[prev_active_df["Site_ID"].isin(recovered_ids)].iterrows():
                            d_start = pd.to_datetime(r.get("Down_Time"), errors="coerce")
                            d_end = pd.to_datetime(now_str)
                            dur_final = (
                                round((d_end - d_start).total_seconds() / 3600.0, 2)
                                if pd.notna(d_start)
                                else r.get("Duration_Hours", 0)
                            )
                            hist_rows.append({
                                "Incident_ID": f"INC-{now_dt.replace('-', '')}-{r['Site_ID']}",
                                "Date_Log": now_dt, "Area": r.get("Area", ""), "Site_ID": r["Site_ID"],
                                "Site_Name": r.get("Site_Name", ""), "Sub_Cluster": r.get("Sub_Cluster", ""),
                                "PIC_FME": r.get("PIC_FME", ""), "Service_Status": r.get("Service_Status", ""),
                                "Priority": r.get("Priority", ""), "Priority_Site_Category": r.get("Priority_Site_Category", ""),
                                "Down_Time": r.get("Down_Time", ""), "Up_Time": now_str,
                                "Duration_Hours": dur_final, "Status_Ticket": "CLOSED / UP",
                                "All_Alarms_Combined": r.get("All_Alarms_Combined", ""),
                                "RCA": r.get("RCA", ""), "Detail_Problem": r.get("Detail_Problem", ""),
                                "Last_Updated_At": now_str, "HD_User": hd_user,
                            })

                    # 2) Catat log OPEN terbaru untuk Site Down & Cell Down
                    for _, r in full_df[full_df["Service_Status"].isin(["Site Down", "Cell Down"])].iterrows():
                        hist_rows.append({
                            "Incident_ID": f"INC-{now_dt.replace('-', '')}-{r['Site_ID']}",
                            "Date_Log": now_dt, "Area": r["Area"], "Site_ID": r["Site_ID"],
                            "Site_Name": r["Site_Name"], "Sub_Cluster": r["Sub_Cluster"],
                            "PIC_FME": r["PIC_FME"], "Service_Status": r["Service_Status"],
                            "Priority": r["Priority"], "Priority_Site_Category": r["Priority_Site_Category"],
                            "Down_Time": r["Down_Time"], "Up_Time": "-",
                            "Duration_Hours": r["Duration_Hours"], "Status_Ticket": "OPEN",
                            "All_Alarms_Combined": r["All_Alarms_Combined"],
                            "RCA": r["RCA"], "Detail_Problem": r["Detail_Problem"],
                            "Last_Updated_At": now_str, "HD_User": hd_user,
                        })

                    if hist_rows:
                        append_tab_rows(sh, "History_Log", pd.DataFrame(hist_rows), ORDERED_HIST_COLS)

                    # 3) Rekap Snapshot_History per jam
                    snap_rows = []
                    for area_val in ["KOTAWARINGIN RAYA", "KETAPANG"]:
                        a_df = full_df[full_df["Area"] == area_val]
                        sd_cd = a_df[a_df["Service_Status"].isin(["Site Down", "Cell Down"])]
                        d_num = pd.to_numeric(sd_cd["Duration_Hours"], errors="coerce").fillna(0)
                        snap_rows.append({
                            "Snapshot_ID": f"SNAP-{now_dt.replace('-', '')}-{now_str[11:16].replace(':', '')}-{area_val[:3]}",
                            "Update_Timestamp": now_str, "Update_Date": now_dt, "Update_Hour": now_str[11:13] + ":00",
                            "HD_User": hd_user, "Area": area_val,
                            "Total_Site_Down": len(a_df[a_df["Service_Status"] == "Site Down"]),
                            "Total_Cell_Down": len(a_df[a_df["Service_Status"] == "Cell Down"]),
                            "Total_Enva_Only": len(a_df[a_df["Service_Status"] == "Enva Only"]),
                            "P1_Down": len(sd_cd[sd_cd["Priority"] == "P1"]),
                            "P2_Down": len(sd_cd[sd_cd["Priority"] == "P2"]),
                            "P3_Down": len(sd_cd[sd_cd["Priority"] == "P3"]),
                            "Duration_GT_12H": int((d_num >= 12).sum()),
                            "Duration_LT_12H": int((d_num < 12).sum()),
                            "RCA_Power": len(sd_cd[sd_cd["RCA"] == "Power"]),
                            "RCA_Transmission": len(sd_cd[sd_cd["RCA"] == "Transmission"]),
                            "RCA_Radio": len(sd_cd[sd_cd["RCA"] == "Radio"]),
                            "RCA_3rdParty": len(sd_cd[sd_cd["RCA"] == "3rd Party"]),
                            "RCA_Others": len(sd_cd[~sd_cd["RCA"].isin(["Power", "Transmission", "Radio", "3rd Party"])]),
                        })
                    append_tab_rows(sh, "Snapshot_History", pd.DataFrame(snap_rows), ORDERED_SNAP_COLS)
                    st.session_state["active_df"] = full_df
                    st.success(
                        f"Tersimpan ke Google Sheets! ({len(recovered_ids)} site tercatat CLOSED/UP, snapshot {now_str} terekam)."
                    )

# ---------- TAB 2: CAPTURE SUMMARY & AUTO-BROADCAST WA ----------
with tab_bc:
    b_df = st.session_state.get("draft_df", prev_active_df)
    if b_df.empty:
        st.info("Belum ada data untuk di-capture atau di-broadcast. Drop file alarm di tab 1️⃣ terlebih dahulu.")
    else:
        upd_lbl = b_df["Update_Timestamp"].iloc[0] if "Update_Timestamp" in b_df.columns else datetime.now(WIB).strftime("%Y-%m-%d %H:%M")

        st.markdown(
            f"""
            <div class="capture-banner">
                <div style="font-size:20px; font-weight:800; letter-spacing:0.3px;">
                    NETWORK MONITORING SUMMARY — NOP PANGKALAN BUN
                </div>
                <div style="font-size:13px; color:#cbd5e1; margin-top:3px;">
                    ⏰ Update: <b>{upd_lbl} WIB</b> &nbsp;|&nbsp; 👤 Petugas: <b>{hd_user}</b> &nbsp;|&nbsp; Area: Kotawaringin Raya & Ketapang
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        sd_cd_all = b_df[b_df["Service_Status"].isin(["Site Down", "Cell Down"])]
        dur_all = pd.to_numeric(sd_cd_all["Duration_Hours"], errors="coerce").fillna(0)

        k1, k2, k3, k4, k5 = st.columns(5)
        kpi_items = [
            (k1, "Site Down", len(b_df[b_df["Service_Status"] == "Site Down"]), "#dc2626"),
            (k2, "Pure Cell Down", len(b_df[b_df["Service_Status"] == "Cell Down"]), "#d97706"),
            (k3, "Enva Only", len(b_df[b_df["Service_Status"] == "Enva Only"]), "#2563eb"),
            (k4, "Priority P1 (SD+CD)", len(sd_cd_all[sd_cd_all["Priority"] == "P1"]), "#991b1b"),
            (k5, "Durasi > 12 Jam", int((dur_all >= 12).sum()), "#7c3aed"),
        ]
        for col_obj, lbl, val, clr in kpi_items:
            col_obj.markdown(
                f"""
                <div class="kpi-card" style="border-top: 4px solid {clr};">
                    <div class="kpi-val" style="color:{clr};">{val}</div>
                    <div class="kpi-lbl">{lbl}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.write("")
        col_ktw, col_ktp = st.columns(2)
        for container, area_nm in [(col_ktw, "KOTAWARINGIN RAYA"), (col_ktp, "KETAPANG")]:
            with container:
                sub_a = b_df[b_df["Area"] == area_nm]
                sub_act = sub_a[sub_a["Service_Status"].isin(["Site Down", "Cell Down"])]
                st.markdown(
                    f"**{area_nm}** — SD: `{len(sub_a[sub_a['Service_Status']=='Site Down'])}` | "
                    f"CD: `{len(sub_a[sub_a['Service_Status']=='Cell Down'])}` | "
                    f"Enva: `{len(sub_a[sub_a['Service_Status']=='Enva Only'])}`"
                )
                rows_sum = []
                for sc in sorted(sub_act["Sub_Cluster"].astype(str).unique()):
                    sc_d = sub_act[sub_act["Sub_Cluster"] == sc]
                    dn = pd.to_numeric(sc_d["Duration_Hours"], errors="coerce").fillna(0)
                    rows_sum.append({
                        "Sub Cluster": sc,
                        "P1": len(sc_d[sc_d["Priority"] == "P1"]),
                        "P2": len(sc_d[sc_d["Priority"] == "P2"]),
                        "P3": len(sc_d[sc_d["Priority"] == "P3"]),
                        "<12J": int((dn < 12).sum()),
                        ">12J": int((dn >= 12).sum()),
                        "Total": len(sc_d),
                    })
                if rows_sum:
                    st.dataframe(pd.DataFrame(rows_sum), use_container_width=True, hide_index=True)
                else:
                    st.caption("Tidak ada Site Down / Cell Down aktif.")

        png_bytes = generate_capture_png(b_df, upd_lbl, hd_user)
        dl_col1, dl_col2 = st.columns([1.6, 3.4])
        with dl_col1:
            st.download_button(
                "📸 Download Gambar Capture (PNG) untuk WA",
                data=png_bytes,
                file_name=f"Summary_BC_PBUN_{datetime.now(WIB).strftime('%Y%m%d_%H%M')}.png",
                mime="image/png",
                type="primary",
                use_container_width=True,
            )
        with dl_col2:
            with st.expander("👁️ Preview Gambar PNG Siap Kirim WA"):
                st.image(png_bytes, use_container_width=True)

        st.divider()
        st.subheader("📲 Generate Teks Broadcast WhatsApp")
        bc1, bc2, bc3, bc4 = st.columns(4)
        b_area = bc1.selectbox("Area BC", ["SEMUA AREA", "KOTAWARINGIN RAYA", "KETAPANG"])
        b_svc = bc2.selectbox("Service BC", ["Site Down", "Cell Down", "Enva Only", "SEMUA SERVICE"])
        sub_clusters = ["SEMUA SUB CLUSTER"] + sorted(b_df["Sub_Cluster"].astype(str).unique().tolist())
        b_sc = bc3.selectbox("Sub Cluster BC", sub_clusters)
        b_prio = bc4.selectbox("Priority BC", ["SEMUA PRIORITY", "P1", "P2", "P3", "UNMAPPED"])

        wa_text = build_wa_broadcast(b_df, b_area, b_svc, b_sc, b_prio, hd_user)
        wa_link = f"https://wa.me/?text={urllib.parse.quote(wa_text)}"

        act_l, act_r = st.columns([1.4, 3.6])
        act_l.link_button("📲 Buka Langsung di WhatsApp", wa_link, use_container_width=True, type="primary")
        act_r.caption("Klik ikon salin (pojok kanan atas kotak di bawah) untuk copy teks BC ke grup WA.")
        st.code(wa_text, language=None)

# ---------- TAB 3: HISTORY DOWN/UP & TREN PER JAM ----------
with tab_hist:
    if sh is None:
        st.warning("Hubungkan Google Sheets Secrets terlebih dahulu untuk membaca riwayat dari `History_Log` & `Snapshot_History`.")
    else:
        snap_df = read_tab(sh, "Snapshot_History")
        hist_df = read_tab(sh, "History_Log")

        if not snap_df.empty and "Update_Timestamp" in snap_df.columns:
            st.subheader("📈 Tren Alarm per Jam Update")
            metric_opt = st.radio(
                "Pilih Metrik Grafik",
                ["Total_Site_Down", "Total_Cell_Down", "Total_Enva_Only", "P1_Down"],
                horizontal=True,
            )
            snap_plot = snap_df.copy()
            snap_plot[metric_opt] = pd.to_numeric(snap_plot[metric_opt], errors="coerce").fillna(0)
            fig_t = px.line(
                snap_plot,
                x="Update_Timestamp",
                y=metric_opt,
                color="Area",
                markers=True,
                title=f"Tren {metric_opt.replace('_', ' ')} per Jam",
            )
            st.plotly_chart(fig_t, use_container_width=True)

        st.subheader("🕒 Riwayat Insiden (Down Time, Up Time & Durasi)")
        if not hist_df.empty:
            hc1, hc2, hc3 = st.columns(3)
            s_site = hc1.text_input("Cari Site ID", placeholder="Contoh: NIK004")
            s_date = hc2.text_input("Filter Tanggal (YYYY-MM-DD)", placeholder="Contoh: 2026-12-05")
            s_stat = hc3.selectbox("Status Tiket", ["SEMUA", "OPEN", "CLOSED / UP"])
            h_view = hist_df.copy()
            if s_site:
                h_view = h_view[h_view["Site_ID"].astype(str).str.contains(s_site.upper(), na=False)]
            if s_date:
                h_view = h_view[h_view["Date_Log"].astype(str).str.contains(s_date.strip(), na=False)]
            if s_stat != "SEMUA":
                h_view = h_view[h_view["Status_Ticket"] == s_stat]
            st.dataframe(h_view, use_container_width=True, hide_index=True)
        else:
            st.info("Belum ada riwayat di `History_Log`.")

# ---------- TAB 4: MASTER DATA (CUKUP UPLOAD SEKALI / JIKA ADA UPDATE PIC) ----------
with tab_master:
    st.subheader("🗂️ Master Data Site (Kotawaringin Raya & Ketapang)")
    st.caption(f"Total site aktif di memori saat ini: **{len(master_df)} site**")

    m_up = st.file_uploader(
        "Upload file `Pangkalan Bun Network Monitoring.xlsx` (untuk isi/update penuh 886 site)",
        type=["xlsx"],
    )
    if m_up:
        parsed_m = parse_master_excel(m_up)
        st.success(f"Terbaca **{len(parsed_m)} site** dari Master Data Kotawaringin & Ketapang.")
        st.session_state["master_df"] = parsed_m
        if sh is not None:
            if st.button("☁️ Simpan Permanen ke Tab Master_Site (Google Sheets)", type="primary"):
                with st.spinner("Mengunggah 886 site ke Google Sheets..."):
                    write_tab_overwrite(sh, "Master_Site", parsed_m, ORDERED_MASTER_COLS)
                st.success("Master_Site di Google Sheets berhasil diperbarui!")
        else:
            st.info("Master Data aktif untuk sesi ini (Mode Lokal). Pasang Secrets untuk simpan permanen.")

    if not master_df.empty:
        st.dataframe(master_df.head(50), use_container_width=True, hide_index=True)
