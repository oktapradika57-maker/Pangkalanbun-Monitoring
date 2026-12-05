import io
import json
import re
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

# --- KONFIGURASI HALAMAN (FULL WIDTH, TANPA SIDEBAR, ANTI-TERPOTONG) ---
st.set_page_config(
    page_title="BC HD Monitoring - NOP Pangkalan Bun",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
        /* Sembunyikan sidebar sepenuhnya */
        [data-testid="stSidebar"], [data-testid="collapsedControl"] {
            display: none !important;
        }
        /* Beri ruang aman di bawah top bar Streamlit Cloud agar tidak terpotong */
        .block-container {
            padding-top: 3.6rem !important;
            padding-bottom: 2rem !important;
            padding-left: 2rem !important;
            padding-right: 2rem !important;
            max-width: 1440px;
        }
        .app-header-bar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 10px;
            background: linear-gradient(90deg, #0f172a 0%, #1e3a8a 100%);
            color: #ffffff;
            padding: 14px 20px;
            border-radius: 12px;
            margin-bottom: 14px;
            box-shadow: 0 2px 6px rgba(15, 23, 42, 0.14);
        }
        .app-header-title {
            font-size: 20px;
            font-weight: 800;
            letter-spacing: 0.2px;
            margin: 0;
            line-height: 1.25;
        }
        .app-header-sub {
            font-size: 12.5px;
            color: #cbd5e1;
            margin-top: 2px;
        }
        .status-pill-ok {
            background: rgba(34, 197, 94, 0.18);
            border: 1px solid #4ade80;
            color: #bbf7d0;
            padding: 6px 14px;
            border-radius: 999px;
            font-size: 12.5px;
            font-weight: 700;
            white-space: nowrap;
        }
        .status-pill-warn {
            background: rgba(251, 146, 60, 0.20);
            border: 1px solid #fb923c;
            color: #fed7aa;
            padding: 6px 14px;
            border-radius: 999px;
            font-size: 12.5px;
            font-weight: 700;
            white-space: nowrap;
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
            font-size: 28px;
            font-weight: 800;
            line-height: 1.1;
            margin-bottom: 4px;
        }
        .kpi-lbl {
            font-size: 11.5px;
            font-weight: 700;
            color: #475569;
            letter-spacing: 0.4px;
            text-transform: uppercase;
        }
        .capture-banner {
            background: linear-gradient(90deg, #0f172a 0%, #1e3a8a 100%);
            color: white;
            padding: 15px 20px;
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

HD_PRESETS = {
    "HD 1": "",
    "HD 2": "",
    "HD 3": "",
    "HD 4": "",
}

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


# --- HELPER AMAN & PEMBERSIH FORMAT WA ---
def safe_col_sum(df_in, col_name, default_per_row=0):
    if df_in is None or df_in.empty:
        return 0
    if col_name not in df_in.columns:
        return int(len(df_in) * default_per_row)
    return int(pd.to_numeric(df_in[col_name], errors="coerce").fillna(default_per_row).sum())


def fmt_duration_wa(hours_val):
    try:
        total_min = int(round(float(hours_val) * 60))
    except Exception:
        return "0:00"
    if total_min < 0:
        total_min = 0
    days, rem_min = divmod(total_min, 1440)
    hrs, mins = divmod(rem_min, 60)
    if days > 0:
        return f"{days}d{hrs}:{mins:02d}"
    return f"{hrs}:{mins:02d}"


def simpul_to_hub(simpul_val):
    s = str(simpul_val).upper().strip()
    if s in ["SIMPUL BESAR", "SIMPUL MEDIUM", "SIMPUL KECIL"] or ("SIMPUL" in s and "END" not in s):
        return "Hub site"
    return "Non Hub site"


def hub_short(hub_val):
    return "Hub" if str(hub_val).strip().lower() == "hub site" else "NonHub"


def clean_pic_short(pic_raw):
    """Ringkas PIC FME untuk WA: hapus 'Vacant', hapus prefix 'TE -'/'MBP -', ganti '|' jadi '/'."""
    s = str(pic_raw or "").strip()
    if s in ["", "-", "nan", "None", "UNMAPPED"]:
        return "-"
    names = []
    for p in s.split("|"):
        cleaned = re.sub(r"^(TE|MBP|SME|FME)\s*[-:]\s*", "", p.strip(), flags=re.I).strip(" -")
        if not cleaned or "vacant" in cleaned.lower():
            continue
        if cleaned not in names:
            names.append(cleaned)
    if not names:
        return "-"
    if len(names) <= 2:
        return "/".join(names)
    return f"{names[0]}/{names[1]}+{len(names) - 2}"


def clean_power_short(mp_raw):
    s = str(mp_raw or "").upper().strip()
    if s in ["PLN", "PLN TP"]:
        return "PLN"
    if "CORPORATE" in s:
        return "Corp"
    if "IN BUILDING" in s:
        return "InBldg"
    if "SPS" in s:
        return "Solar/SPS"
    if "GENSET" in s:
        return "Genset"
    if "SEWA" in s:
        return "SewaDaya"
    return s.title() if s and s != "UNMAPPED" else "-"


def clean_site_name(name_raw, max_len=24):
    s = str(name_raw or "-").replace("\t", " ").strip()
    if len(s) > max_len:
        return s[: max_len - 1].rstrip("_- ") + "…"
    return s


def short_cell_alarms(cd_raw):
    s = str(cd_raw or "").strip()
    if s in ["", "-", "nan", "None"]:
        return "-"
    s = s.replace("Cell interruption alarm", "Cell Int")
    s = s.replace("LTE cell outage", "LTE Outage")
    s = s.replace("Cell sleeping alarm", "Cell Sleep")
    s = s.replace("Cell shutdown alarm", "Cell Shut")
    return s.replace("; ", ", ")


def detect_tech(sd_sub, cd_sub):
    techs = []
    all_txt = " ".join(
        sd_sub["Alarm Name"].astype(str).tolist()
        + sd_sub["Alarm Source"].astype(str).tolist()
        + cd_sub["Alarm Name"].astype(str).tolist()
        + cd_sub["Alarm Source"].astype(str).tolist()
    ).upper()
    if "5G" in all_txt or "NR" in all_txt:
        techs.append("5G")
    if "LTE" in all_txt or "M41" in all_txt or "MD0" in all_txt or "MD1" in all_txt or "ME IS BROKEN" in all_txt:
        techs.append("4G")
    if "ABIS" in all_txt or "MG0" in all_txt or "MG1" in all_txt or "M21" in all_txt:
        techs.append("2G")
    return ",".join(techs) if techs else "4G,2G"


def count_class_summary(df_sub):
    if df_sub.empty or "Site_Class" not in df_sub.columns:
        return "(D: 0, P: 0, G: 0, S: 0, B: 0)"
    cls = df_sub["Site_Class"].astype(str).str.upper().str.strip()
    d = int((cls == "DIAMOND").sum())
    p = int((cls == "PLATINUM").sum())
    g = int((cls == "GOLD").sum())
    s = int((cls == "SILVER").sum())
    b = int((cls == "BRONZE").sum())
    return f"(D: {d}, P: {p}, G: {g}, S: {s}, B: {b})"


def rca_short_code(rca_val):
    r = str(rca_val).lower().strip()
    if "power" in r:
        return "PWR"
    if "trans" in r:
        return "TRM"
    if "radio" in r:
        return "RAD"
    if "3rd" in r:
        return "3RD"
    return "OTH"


# --- MESIN DIAGNOSA VALID: KORELASI SITE DOWN vs ENVA vs CELL DOWN ---
def diagnose_site_alarm(service, sd_alarms_set, cd_alarms_set, ev_alarms_set):
    """Mengembalikan (auto_rca, diagnosa_lengkap_tabel, diagnosa_ringkas_wa)."""
    sd_lower = {str(a).lower().strip() for a in sd_alarms_set}
    ev_lower = {str(a).lower().strip() for a in ev_alarms_set}

    has_me_broken = any("server and the me is broken" in a for a in sd_lower)
    has_abis_broken = any("abis control link broken" in a for a in sd_lower)
    has_both_sd = has_me_broken and has_abis_broken

    has_input_off = any("input power-off" in a or "input power off" in a for a in ev_lower)
    has_mains_fail = any(a == "mains fail" or ("mains fail" in a and "not_mains" not in a) for a in ev_lower)
    has_genset_fail = any("genset fail" in a for a in ev_lower)
    has_genset_run = any("genset running" in a for a in ev_lower)
    has_low_batt = any("low batt" in a for a in ev_lower)

    if service == "Site Down":
        if has_input_off:
            tags = []
            if has_genset_fail:
                tags.append("Genset Fail")
            elif has_genset_run:
                tags.append("Genset Run")
            if has_mains_fail:
                tags.append("Mains Fail")
            if has_low_batt:
                tags.append("Low Batt")
            extra_str = f" ({', '.join(tags)})" if tags else ""
            short_wa = f"Power Down ({', '.join(tags)})" if tags else "Power Down (Input Off)"
            if has_both_sd:
                return "Power", f"Confirmed Power Down (Input Power-Off + Abis & ME Broken){extra_str}", short_wa
            return "Power", f"Power Down (Input Power-Off){extra_str}", short_wa

        if has_genset_fail:
            return "Power", "Power Down — Genset Gagal Running (Tanpa Input Power-Off)", "Power (Genset Fail)"
        if has_genset_run:
            return "Transmission", "Transmisi / Impact (Genset Running, No Input Power-Off)", "Transmisi/Impact (Genset Run)"
        if has_mains_fail and has_low_batt:
            return "Power", "Indikasi Power — Pemadaman & Low Batt (No Input Power-Off)", "Power (Mains Fail, Low Batt)"
        if has_mains_fail:
            return "Power", "Indikasi Power — Mains Fail / Pemadaman (No Input Power-Off)", "Power (Mains Fail)"
        if has_low_batt:
            return "Power", "Indikasi Power — Low Batt (No Input Power-Off)", "Power (Low Batt)"

        if has_both_sd:
            return "Transmission", "Transmisi / Impact (Abis & ME Broken, No Input Power-Off)", "Transmisi/Impact"
        return "Transmission", "Transmisi / Impact (No Input Power-Off)", "Transmisi/Impact"

    elif service == "Cell Down":
        if has_input_off:
            return "Power", "Cell Down + Input Power-Off (Indikasi Power/Rectifier)", "Power/Input Off"
        if has_genset_fail:
            return "Power", "Cell Down + Genset Gagal Running", "Genset Fail"
        if has_mains_fail and has_low_batt:
            return "Power", "Cell Down + Mains Fail & Low Batt (Baterai Kritis)", "Mains Fail & Low Batt"
        if has_mains_fail:
            return "Power", "Cell Down + Mains Fail (Pemadaman, Backup Baterai)", "Mains Fail (Backup Batt)"
        if has_low_batt:
            return "Power", "Cell Down + Low Batt", "Low Batt"
        if has_genset_run:
            return "Radio", "Cell Down (Genset Running — Cek Radio/RRU)", "Radio/RRU (Genset Run)"
        return "Radio", "Cell Down Murni (Cek Radio/RRU/Modul)", "Cek Radio/RRU"

    else:
        notes, short_tags = [], []
        if has_input_off:
            notes.append("Input Power-Off (Kritis)")
            short_tags.append("Input Off")
        if has_genset_fail:
            notes.append("Genset Gagal Running")
            short_tags.append("Genset Fail")
        if has_genset_run:
            notes.append("Genset Sedang Running")
            short_tags.append("Genset Run")
        if has_mains_fail and has_low_batt:
            notes.append("Pemadaman — Baterai Kritis (Low Batt)")
            short_tags.append("Batt Kritis")
        elif has_mains_fail:
            notes.append("Pemadaman — Masih Backup Baterai")
            short_tags.append("Backup Batt")
        elif has_low_batt:
            notes.append("Baterai Low Batt")
            short_tags.append("Low Batt")
        if not notes:
            fallback = ", ".join(sorted(ev_alarms_set)) if ev_alarms_set else "Alarm Enva"
            return "Power", fallback, fallback
        return "Power", " | ".join(notes), ", ".join(short_tags)


def describe_single_enva_alarm(alarm_name, site_is_down=False):
    al = str(alarm_name).lower().strip()
    if "input power-off" in al or "input power off" in al:
        return "Site Down" if site_is_down else "Input Off"
    if "genset fail" in al:
        return "Genset Gagal Run"
    if "genset running" in al:
        return "Genset Running"
    if al == "mains fail" or ("mains fail" in al and "not_mains" not in al):
        return "Site Down" if site_is_down else "Backup Batt"
    if "low batt" in al:
        return "Low Batt"
    if "rect" in al:
        return "Rect Fail"
    if "temp" in al:
        return "High Temp"
    return str(alarm_name)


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
    sd_site_set = set(sd["Site ID"])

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

        sd_set = set(s_sd["Alarm Name"].dropna().unique())
        cd_set = set(s_cd["Alarm Name"].dropna().unique())
        ev_set = set(s_ev["Alarm Name"].dropna().unique())

        sd_alarms = "; ".join(sorted(sd_set))
        cd_alarms = (
            "; ".join([f"{k} ({v}x)" for k, v in s_cd.groupby("Alarm Name").size().to_dict().items()])
            if len(s_cd) > 0
            else ""
        )
        ev_alarms = "; ".join(sorted(ev_set))

        parts = []
        if sd_alarms:
            parts.append(f"[SD] {sd_alarms}")
        if cd_alarms:
            parts.append(f"[CD] {cd_alarms}")
        if ev_alarms:
            parts.append(f"[ENVA] {ev_alarms}")
        all_combined = " | ".join(parts)

        auto_rca, auto_diag, auto_diag_wa = diagnose_site_alarm(service, sd_set, cd_set, ev_set)
        tech_lbl = detect_tech(s_sd, s_cd) if service in ["Site Down", "Cell Down"] else "-"

        prev_rec = prev_map.get(sid, {})
        prev_rca = str(prev_rec.get("RCA", "")).strip()
        rca = prev_rca if prev_rca not in ["", "-", "None", "nan", "Cek Power/Trans", "Blank"] else auto_rca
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
                "SD_NE_Count": len(s_sd),
                "Tech": tech_lbl,
                "Enva_Alarms": ev_alarms or "-",
                "All_Alarms_Combined": all_combined,
                "Diagnosa_Alarm": auto_diag,
                "Diagnosa_WA": auto_diag_wa,
                "RCA": rca,
                "Detail_Problem": detail,
                "HD_User": hd_user,
            }
        )

    res = pd.DataFrame(rows)
    if res.empty:
        return res, pd.DataFrame(), update_ts, update_date

    m_enriched = pd.DataFrame()
    if not master_df.empty and "Site_ID" in master_df.columns:
        m = master_df.copy()
        m["Site_ID"] = m["Site_ID"].astype(str).str.strip()
        m_cols = [
            "Site_ID", "Site_Name", "Area", "Sub_Cluster", "FME_Name",
            "PIC_Wali_Site_L1", "HP_PIC_Wali_Site_L1", "Priority",
            "Priority_Site_Category", "Site_Class", "Simpul",
            "Main_Power", "Main_Transport",
        ]
        avail = [c for c in m_cols if c in m.columns]
        m_enriched = m[avail].drop_duplicates("Site_ID").rename(columns={"Area": "Area_Master"})
        res = res.merge(m_enriched, on="Site_ID", how="left")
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
        "Priority", "Priority_Site_Category", "Site_Class", "Simpul",
        "Main_Power", "Main_Transport",
    ]:
        if col not in res.columns:
            res[col] = "UNMAPPED"
        res[col] = res[col].fillna("UNMAPPED").replace("", "UNMAPPED")

    res["Hub_Status"] = res["Simpul"].apply(simpul_to_hub)

    enva_detail_df = pd.DataFrame()
    if not ev.empty:
        ev_c = ev.copy()
        ev_c = ev_c.rename(columns={"Site ID": "Site_ID", "Area_File": "Area"})
        ev_c["Duration_Hours"] = ev_c["First Occurred On"].apply(
            lambda x: round((now_wib - x).total_seconds() / 3600.0, 2) if pd.notna(x) else 0.0
        )
        ev_c["Site_Is_Down"] = ev_c["Site_ID"].isin(sd_site_set)
        ev_c["Status_Enva"] = ev_c.apply(
            lambda r: describe_single_enva_alarm(r["Alarm Name"], r["Site_Is_Down"]), axis=1
        )
        if not m_enriched.empty:
            ev_c = ev_c.merge(m_enriched, on="Site_ID", how="left")
            if "Area_Master" in ev_c.columns:
                ev_c["Area"] = ev_c["Area_Master"].where(
                    ev_c["Area_Master"].notna() & (ev_c["Area_Master"].astype(str).str.strip() != ""),
                    ev_c["Area"],
                )
        for c in ["Site_Name", "Sub_Cluster", "Site_Class", "Simpul", "Main_Power", "Priority"]:
            if c not in ev_c.columns:
                ev_c[c] = "UNMAPPED"
            ev_c[c] = ev_c[c].fillna("UNMAPPED").replace("", "UNMAPPED")
        ev_c["Hub_Status"] = ev_c["Simpul"].apply(simpul_to_hub)
        ev_c = (
            ev_c.sort_values("First Occurred On")
            .drop_duplicates(subset=["Site_ID", "Alarm Name"], keep="first")
            .reset_index(drop=True)
        )
        enva_detail_df = ev_c

    extra_cols = ["Simpul", "Hub_Status", "Tech", "SD_NE_Count", "Diagnosa_Alarm", "Diagnosa_WA"]
    final_cols = ORDERED_ACTIVE_COLS + [c for c in extra_cols if c not in ORDERED_ACTIVE_COLS]
    return res[final_cols], enva_detail_df, update_ts, update_date


def enrich_loaded_active(active_df, master_df):
    """Lengkapi kolom bantu secara aman agar tidak pernah terjadi KeyError / AttributeError."""
    if active_df is None or active_df.empty:
        return pd.DataFrame()
    df = active_df.copy()
    if "Simpul" not in df.columns:
        if master_df is not None and not master_df.empty and "Site_ID" in master_df.columns and "Simpul" in master_df.columns:
            s_map = master_df.drop_duplicates("Site_ID").set_index("Site_ID")["Simpul"].to_dict()
            df["Simpul"] = df["Site_ID"].map(s_map).fillna("END SITE")
        else:
            df["Simpul"] = "END SITE"
    if "Hub_Status" not in df.columns:
        df["Hub_Status"] = df["Simpul"].apply(simpul_to_hub)
    if "Tech" not in df.columns:
        df["Tech"] = "4G,2G"
    if "SD_NE_Count" not in df.columns:
        df["SD_NE_Count"] = 2
    if "CD_Cell_Count" not in df.columns:
        df["CD_Cell_Count"] = 0
    if "Diagnosa_Alarm" not in df.columns or "Diagnosa_WA" not in df.columns:
        diags, diags_wa = [], []
        for _, r in df.iterrows():
            sd_s = set(str(r.get("SD_Alarms", "")).split("; ")) - {"", "-", "nan", "None"}
            cd_s = set(str(r.get("CD_Alarms_All", "")).split("; ")) - {"", "-", "nan", "None"}
            ev_s = set(str(r.get("Enva_Alarms", "")).split("; ")) - {"", "-", "nan", "None"}
            _, d_txt, d_wa = diagnose_site_alarm(r.get("Service_Status", "Site Down"), sd_s, cd_s, ev_s)
            diags.append(d_txt)
            diags_wa.append(d_wa)
        df["Diagnosa_Alarm"] = diags
        df["Diagnosa_WA"] = diags_wa
    return df


# --- 3 GENERATOR TEKS BROADCAST WHATSAPP RAPI & RINGKAS ---
def build_wa_enva(enva_df, active_df, area_filter, hub_filter, pic_header, upd_ts):
    dt_obj = pd.to_datetime(upd_ts, errors="coerce")
    date_str = dt_obj.strftime("%d-%b-%Y") if pd.notna(dt_obj) else datetime.now(WIB).strftime("%d-%b-%Y")
    time_str = dt_obj.strftime("%H:%M") if pd.notna(dt_obj) else datetime.now(WIB).strftime("%H:%M")

    if enva_df is None or enva_df.empty:
        rows = []
        for _, r in active_df.iterrows():
            ev_raw = str(r.get("Enva_Alarms", "")).strip()
            if ev_raw in ["", "-", "nan", "None"]:
                continue
            for al in [x.strip() for x in ev_raw.split(";") if x.strip()]:
                rows.append({
                    "Site_ID": r["Site_ID"],
                    "Site_Name": r.get("Site_Name", "-"),
                    "Area": r.get("Area", "-"),
                    "Site_Class": r.get("Site_Class", "-"),
                    "Main_Power": r.get("Main_Power", "-"),
                    "Hub_Status": r.get("Hub_Status", "Non Hub site"),
                    "Alarm Name": al,
                    "First Occurred On": pd.to_datetime(r.get("Down_Time"), errors="coerce"),
                    "Duration_Hours": pd.to_numeric(r.get("Duration_Hours", 0), errors="coerce"),
                    "Site_Is_Down": r.get("Service_Status") == "Site Down",
                    "Status_Enva": describe_single_enva_alarm(al, r.get("Service_Status") == "Site Down"),
                })
        sub = pd.DataFrame(rows)
    else:
        sub = enva_df.copy()

    if sub.empty:
        return "Tidak ada alarm ENVA aktif untuk filter yang dipilih."

    if area_filter != "SEMUA AREA":
        sub = sub[sub["Area"] == area_filter]
    if hub_filter == "Hub Site Saja":
        sub = sub[sub["Hub_Status"] == "Hub site"]
    elif hub_filter == "Non Hub Saja":
        sub = sub[sub["Hub_Status"] == "Non Hub site"]

    if sub.empty:
        return f"Tidak ada alarm ENVA aktif untuk filter ({area_filter} / {hub_filter})."

    uniq_sites = sub.drop_duplicates("Site_ID")
    hub_cnt = int((uniq_sites["Hub_Status"] == "Hub site").sum()) if "Hub_Status" in uniq_sites.columns else 0
    nonhub_cnt = len(uniq_sites) - hub_cnt
    scope_lbl = "Hubsite" if hub_filter == "Hub Site Saja" else area_filter

    lines = [
        f"Date : {date_str}",
        f"Time : {time_str} WIB",
        f"PIC  : {pic_header}",
        "------------------------------------------",
        f"⚠️ *Summary ENVA {scope_lbl}: {len(sub)} Alarms*",
        f"💎 Class: {count_class_summary(uniq_sites)}",
        f"📡 Hub/Nonhub: (Hub: {hub_cnt}, Nonhub: {nonhub_cnt})",
        "",
    ]

    alarm_order = [
        "MAINS FAIL",
        "LOW BATT",
        "INPUT POWER-OFF",
        "GENSET FAIL",
        "GENSET RUNNING",
        "MODULE RECT FAIL",
        "HIGH TEMP",
    ]
    sub["Alarm_Upper"] = sub["Alarm Name"].astype(str).str.upper().str.strip()
    present_alarms = list(sub["Alarm_Upper"].unique())
    ordered_alarms = [a for a in alarm_order if a in present_alarms] + sorted(
        [a for a in present_alarms if a not in alarm_order]
    )

    for al_name in ordered_alarms:
        grp = sub[sub["Alarm_Upper"] == al_name].copy()
        grp["dur_num"] = pd.to_numeric(grp["Duration_Hours"], errors="coerce").fillna(0)
        grp = grp.sort_values("dur_num", ascending=True)
        lines.append(f"*{al_name}* : {len(grp)}")
        for _, r in grp.iterrows():
            occ = pd.to_datetime(r.get("First Occurred On"), errors="coerce")
            occ_str = occ.strftime("%d-%b %H:%M") if pd.notna(occ) else "-"
            cls_u = str(r.get("Site_Class", "-")).upper()
            mp = clean_power_short(r.get("Main_Power", "-"))
            dur_s = fmt_duration_wa(r["dur_num"])
            sname = clean_site_name(r.get("Site_Name", "-"), 22)
            st_e = str(r.get("Status_Enva", ""))
            lines.append(
                f"- {occ_str} | *{r['Site_ID']}* {sname} | *{cls_u}* | {mp} | {dur_s} | {st_e}"
            )
        lines.append("")

    return "\n".join(lines).strip()


def build_wa_site_down(active_df, area_filter, sub_cluster_filter, prio_filter, pic_header, upd_ts, compact_mode=True):
    sub = active_df[active_df["Service_Status"] == "Site Down"].copy()
    if area_filter != "SEMUA AREA":
        sub = sub[sub["Area"] == area_filter]
    if sub_cluster_filter != "SEMUA SUB CLUSTER":
        sub = sub[sub["Sub_Cluster"] == sub_cluster_filter]
    if prio_filter != "SEMUA PRIORITY":
        sub = sub[sub["Priority"] == prio_filter]

    dt_obj = pd.to_datetime(upd_ts, errors="coerce")
    date_str = dt_obj.strftime("%d-%b-%Y") if pd.notna(dt_obj) else datetime.now(WIB).strftime("%d-%b-%Y")
    time_str = dt_obj.strftime("%H:%M") if pd.notna(dt_obj) else datetime.now(WIB).strftime("%H:%M")

    if sub.empty:
        return f"Date : {date_str}\nTime : {time_str} WIB\nPIC  : {pic_header}\n------------------------------------------\n✅ Tidak ada Site Down aktif ({area_filter})."

    sub["dur_num"] = pd.to_numeric(sub["Duration_Hours"], errors="coerce").fillna(0)
    total_ne = safe_col_sum(sub, "SD_NE_Count", default_per_row=2)
    total_cell = safe_col_sum(sub, "CD_Cell_Count", default_per_row=0)
    hub_cnt = int((sub["Hub_Status"] == "Hub site").sum()) if "Hub_Status" in sub.columns else 0
    nonhub_cnt = len(sub) - hub_cnt

    pwr_cnt = int((sub["RCA"].astype(str).str.lower() == "power").sum())
    trm_cnt = int((sub["RCA"].astype(str).str.lower() == "transmission").sum())

    lines = [
        f"Date : {date_str}",
        f"Time : {time_str} WIB",
        f"PIC  : {pic_header}",
        "------------------------------------------",
        f"❗ *Total Site Down ({area_filter}): {len(sub)} Site, {total_ne} NE, {total_cell} Cell*",
        f"💎 Class: {count_class_summary(sub)}",
        f"📡 Hub: (Hub: {hub_cnt}, Nonhub: {nonhub_cnt}) | 🔎 PWR: {pwr_cnt}, TRM: {trm_cnt}",
        "",
    ]

    buckets = [
        ("Down > 1 Day", sub[sub["dur_num"] >= 24]),
        ("Down 12-24 Hours", sub[(sub["dur_num"] >= 12) & (sub["dur_num"] < 24)]),
        ("Down 6-12 Hours", sub[(sub["dur_num"] >= 6) & (sub["dur_num"] < 12)]),
        ("Down 3-6 Hours", sub[(sub["dur_num"] >= 3) & (sub["dur_num"] < 6)]),
        ("Down 0-3 Hours", sub[sub["dur_num"] < 3]),
    ]

    for b_title, b_df in buckets:
        if b_df.empty:
            continue
        b_df = b_df.sort_values("dur_num", ascending=False)
        b_ne = safe_col_sum(b_df, "SD_NE_Count", default_per_row=2)
        b_cell = safe_col_sum(b_df, "CD_Cell_Count", default_per_row=0)
        lines.append(f"*{b_title}* - _({len(b_df)} Sites, {b_ne} NE, {b_cell} Cell)_")
        for _, r in b_df.iterrows():
            tech = r.get("Tech", "4G,2G")
            cls_u = str(r.get("Site_Class", "-")).upper()
            prio = str(r.get("Priority", "-"))
            mp = clean_power_short(r.get("Main_Power", "-"))
            hub_s = hub_short(r.get("Hub_Status", "Non Hub site"))
            dur_s = fmt_duration_wa(r["dur_num"])
            pic_s = clean_pic_short(r.get("PIC_FME", "-"))
            diag_s = str(r.get("Diagnosa_WA", r.get("Diagnosa_Alarm", "-")))
            rca_cd = rca_short_code(r.get("RCA", ""))
            remark = str(r.get("Detail_Problem", "")).strip()
            rem_part = f" | {remark}" if remark and remark not in ["-", "nan", "None"] else ""

            if compact_mode:
                sname = clean_site_name(r.get("Site_Name", "-"), 20)
                lines.append(
                    f"- *{r['Site_ID']}* {sname}({tech}) | *{cls_u}* ({prio}) | {mp}/{hub_s} | "
                    f"{dur_s} | {pic_s} | {diag_s} | *{rca_cd}*{rem_part}"
                )
            else:
                lines.append(
                    f"- *{r['Site_ID']}* {r['Site_Name']}({tech}) | *{cls_u}* | {r.get('Priority_Site_Category', '-')} | "
                    f"{mp} | {hub_s} | {dur_s} | {r['Sub_Cluster']} | {pic_s}\n"
                    f"  ↳ {diag_s} | *{rca_cd}*{rem_part}"
                )
        lines.append("")

    return "\n".join(lines).strip()


def build_wa_cell_down(active_df, area_filter, sub_cluster_filter, prio_filter, pic_header, upd_ts, compact_mode=True):
    sub = active_df[active_df["Service_Status"] == "Cell Down"].copy()
    if area_filter != "SEMUA AREA":
        sub = sub[sub["Area"] == area_filter]
    if sub_cluster_filter != "SEMUA SUB CLUSTER":
        sub = sub[sub["Sub_Cluster"] == sub_cluster_filter]
    if prio_filter != "SEMUA PRIORITY":
        sub = sub[sub["Priority"] == prio_filter]

    dt_obj = pd.to_datetime(upd_ts, errors="coerce")
    date_str = dt_obj.strftime("%d-%b-%Y") if pd.notna(dt_obj) else datetime.now(WIB).strftime("%d-%b-%Y")
    time_str = dt_obj.strftime("%H:%M") if pd.notna(dt_obj) else datetime.now(WIB).strftime("%H:%M")

    if sub.empty:
        return f"Date : {date_str}\nTime : {time_str} WIB\nPIC  : {pic_header}\n------------------------------------------\n✅ Tidak ada Pure Cell Down aktif ({area_filter})."

    sub["dur_num"] = pd.to_numeric(sub["Duration_Hours"], errors="coerce").fillna(0)
    total_cell = safe_col_sum(sub, "CD_Cell_Count", default_per_row=0)
    hub_cnt = int((sub["Hub_Status"] == "Hub site").sum()) if "Hub_Status" in sub.columns else 0
    nonhub_cnt = len(sub) - hub_cnt

    lines = [
        f"Date : {date_str}",
        f"Time : {time_str} WIB",
        f"PIC  : {pic_header}",
        "------------------------------------------",
        f"🟡 *Total Pure Cell Down ({area_filter}): {len(sub)} Site, {total_cell} Cell*",
        f"💎 Class: {count_class_summary(sub)}",
        f"📡 Hub/Nonhub: (Hub: {hub_cnt}, Nonhub: {nonhub_cnt})",
        "",
    ]

    buckets = [
        ("Cell Down > 1 Day", sub[sub["dur_num"] >= 24]),
        ("Cell Down 12-24 Hours", sub[(sub["dur_num"] >= 12) & (sub["dur_num"] < 24)]),
        ("Cell Down 6-12 Hours", sub[(sub["dur_num"] >= 6) & (sub["dur_num"] < 12)]),
        ("Cell Down 3-6 Hours", sub[(sub["dur_num"] >= 3) & (sub["dur_num"] < 6)]),
        ("Cell Down 0-3 Hours", sub[sub["dur_num"] < 3]),
    ]

    for b_title, b_df in buckets:
        if b_df.empty:
            continue
        b_df = b_df.sort_values("dur_num", ascending=False)
        b_cell = safe_col_sum(b_df, "CD_Cell_Count", default_per_row=0)
        lines.append(f"*{b_title}* - _({len(b_df)} Sites, {b_cell} Cell)_")
        for _, r in b_df.iterrows():
            cls_u = str(r.get("Site_Class", "-")).upper()
            prio = str(r.get("Priority", "-"))
            dur_s = fmt_duration_wa(r["dur_num"])
            pic_s = clean_pic_short(r.get("PIC_FME", "-"))
            cd_al = short_cell_alarms(r.get("CD_Alarms_All", "-"))
            ev_al = str(r.get("Enva_Alarms", "-")).strip()
            ev_part = f" + ENVA: {ev_al}" if ev_al not in ["", "-", "nan", "None"] else ""
            diag_s = str(r.get("Diagnosa_WA", "-"))
            rca_cd = rca_short_code(r.get("RCA", ""))
            remark = str(r.get("Detail_Problem", "")).strip()
            rem_part = f" | {remark}" if remark and remark not in ["-", "nan", "None"] else ""
            sname = clean_site_name(r.get("Site_Name", "-"), 22) if compact_mode else str(r.get("Site_Name", "-"))

            lines.append(
                f"- *{r['Site_ID']}* {sname} | *{cls_u}* ({prio}) | {dur_s} | {r['Sub_Cluster']} | {pic_s} | *{rca_cd}*\n"
                f"  ↳ Alarm: {cd_al}{ev_part} ({diag_s}){rem_part}"
            )
        lines.append("")

    return "\n".join(lines).strip()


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
        f"Update: {update_ts} WIB   |   PIC HD: {hd_user}   |   Kotawaringin Raya & Ketapang",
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


# ================= HEADER BANNER & KONTROL BAR (ANTI-TERPOTONG) =================
sh, conn_err = connect_gsheet()

badge_html = (
    '<span class="status-pill-ok">🟢 Google Sheets Aktif</span>'
    if sh is not None
    else '<span class="status-pill-warn">🟠 Mode Lokal (Secrets Off)</span>'
)

st.markdown(
    f"""
    <div class="app-header-bar">
        <div>
            <div class="app-header-title">📡 Helpdesk Auto-Broadcast — NOP Pangkalan Bun</div>
            <div class="app-header-sub">Monitoring & Auto-Korelasi Alarm (Kotawaringin Raya & Ketapang)</div>
        </div>
        <div>{badge_html}</div>
    </div>
    """,
    unsafe_allow_html=True,
)

ctrl1, ctrl2, ctrl3 = st.columns([1.2, 2.5, 1.0], vertical_alignment="bottom")
with ctrl1:
    hd_user = st.selectbox("👤 Shift Tim HD", list(HD_PRESETS.keys()))
with ctrl2:
    pic_wa_info = st.text_input(
        "📞 Nama & No. HP PIC (Header WA)",
        value=f"{hd_user}",
        placeholder="Contoh: RIDHA (082352506482)",
    )
with ctrl3:
    if st.button("🔄 Refresh GSheets", use_container_width=True):
        if sh is not None:
            st.session_state["master_df"] = read_tab(sh, "Master_Site")
            st.session_state["active_df"] = read_tab(sh, "Active_Monitoring")
            st.session_state.pop("draft_df", None)
            st.session_state.pop("enva_detail_df", None)
            st.session_state.pop("last_file_sig", None)
            st.rerun()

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
    "1️⃣ Drop Alarm & Analisa",
    "2️⃣ Capture & Broadcast WA",
    "3️⃣ History Down/Up",
    "4️⃣ Master Data",
])

# ---------- TAB 1: DROP ALARM RUTIN, ANALISA VALID, EDIT REMARK, SAVE ----------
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
            corr_df, enva_det_df, upd_ts, upd_date = correlate_alarms(files, master_df, prev_active_df, hd_user)
            st.session_state["draft_df"] = corr_df
            st.session_state["enva_detail_df"] = enva_det_df
            st.session_state["upd_ts"] = upd_ts
            st.session_state["upd_date"] = upd_date
            st.session_state["last_file_sig"] = file_sig
            st.toast(f"Berhasil korelasi {len(corr_df)} site dari {len(files)} file alarm!", icon="✅")

    raw_work = st.session_state.get("draft_df")
    work_df = enrich_loaded_active(raw_work if raw_work is not None else prev_active_df, master_df)

    if work_df.empty:
        st.info("Belum ada data alarm aktif. Drop 6 file Excel alarm di atas (dan pastikan Master Data sudah ter-sync di tab 4️⃣).")
    else:
        sd_only = work_df[work_df["Service_Status"] == "Site Down"]
        sd_pwr = len(sd_only[sd_only["RCA"] == "Power"])
        sd_trm = len(sd_only[sd_only["RCA"] == "Transmission"])
        cd_only = work_df[work_df["Service_Status"] == "Cell Down"]
        ev_only = work_df[work_df["Service_Status"] == "Enva Only"]

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("🔴 Site Down Total", len(sd_only))
        m2.metric("⚡ SD -> Power (Enva Match)", sd_pwr)
        m3.metric("📡 SD -> Transmisi / Impact", sd_trm)
        m4.metric("🟡 Pure Cell Down", len(cd_only))
        m5.metric("🔋 Enva Only (Preventive)", len(ev_only))

        c1, c2, c3, c4 = st.columns([1.2, 1.2, 1.2, 1.7])
        f_area = c1.selectbox("Filter Area", ["SEMUA", "KOTAWARINGIN RAYA", "KETAPANG"])
        f_svc = c2.selectbox("Filter Service", ["Site Down", "Cell Down", "Enva Only", "SEMUA"])
        f_prio = c3.selectbox("Filter Priority", ["SEMUA", "P1", "P2", "P3", "UNMAPPED"])
        search_q = c4.text_input("Cari Site ID / Sub Cluster / Diagnosa", placeholder="Contoh: NIK004 / LAMANDAU / Genset")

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
                | view_df["Diagnosa_Alarm"].astype(str).str.upper().str.contains(q, na=False)
            ]

        show_cols = [
            "Area", "Site_ID", "Site_Name", "Sub_Cluster", "Service_Status",
            "Priority", "Priority_Site_Category", "Hub_Status", "Down_Time",
            "Duration_Hours", "PIC_FME", "All_Alarms_Combined",
            "Diagnosa_Alarm", "RCA", "Detail_Problem",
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
                    options=["Power", "Transmission", "Radio", "3rd Party", "Others"],
                    required=True,
                ),
                "Detail_Problem": st.column_config.TextColumn("Detail Problem (Remark HD)", width="large"),
                "Diagnosa_Alarm": st.column_config.TextColumn("Auto-Diagnosa (SD vs Enva)", width="large"),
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
            st.session_state["draft_df"] = full_df

            if apply_local:
                st.success("Remark diterapkan! Silakan buka tab **2️⃣ Capture & Broadcast WA**.")

            if save_gs and sh is not None:
                with st.spinner("Menyimpan ke Google Sheets..."):
                    write_tab_overwrite(sh, "Active_Monitoring", full_df, ORDERED_ACTIVE_COLS)

                    now_str = st.session_state.get("upd_ts", datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S"))
                    now_dt = st.session_state.get("upd_date", datetime.now(WIB).strftime("%Y-%m-%d"))

                    hist_rows = []
                    prev_ids = set(prev_active_df["Site_ID"]) if not prev_active_df.empty else set()
                    curr_ids = set(full_df["Site_ID"])
                    recovered_ids = prev_ids - curr_ids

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

# ---------- TAB 2: CAPTURE SUMMARY & 3 BROADCAST WA TERPISAH ----------
with tab_bc:
    raw_b = st.session_state.get("draft_df")
    b_df = enrich_loaded_active(raw_b if raw_b is not None else prev_active_df, master_df)
    enva_det = st.session_state.get("enva_detail_df", pd.DataFrame())

    if b_df.empty:
        st.info("Belum ada data untuk di-capture atau di-broadcast. Drop file alarm di tab 1️⃣ terlebih dahulu.")
    else:
        upd_lbl = b_df["Update_Timestamp"].iloc[0] if "Update_Timestamp" in b_df.columns else datetime.now(WIB).strftime("%Y-%m-%d %H:%M")

        st.markdown(
            f"""
            <div class="capture-banner">
                <div style="font-size:19px; font-weight:800; letter-spacing:0.3px;">
                    NETWORK MONITORING SUMMARY — NOP PANGKALAN BUN
                </div>
                <div style="font-size:13px; color:#cbd5e1; margin-top:3px;">
                    ⏰ Update: <b>{upd_lbl} WIB</b> &nbsp;|&nbsp; 👤 PIC: <b>{pic_wa_info}</b> &nbsp;|&nbsp; Area: Kotawaringin Raya & Ketapang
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

        png_bytes = generate_capture_png(b_df, upd_lbl, pic_wa_info)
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
        st.subheader("📲 Broadcast WhatsApp Rapi & Terpisah")

        f1, f2, f3, f4, f5 = st.columns([1.2, 1.3, 1.1, 1.2, 1.2])
        b_area = f1.selectbox("Area BC", ["SEMUA AREA", "KOTAWARINGIN RAYA", "KETAPANG"])
        sub_clusters = ["SEMUA SUB CLUSTER"] + sorted(b_df["Sub_Cluster"].astype(str).unique().tolist())
        b_sc = f2.selectbox("Sub Cluster (SD/CD)", sub_clusters)
        b_prio = f3.selectbox("Priority (SD/CD)", ["SEMUA PRIORITY", "P1", "P2", "P3", "UNMAPPED"])
        b_hub_enva = f4.selectbox("Filter ENVA", ["Semua Site ENVA", "Hub Site Saja", "Non Hub Saja"])
        wa_style = f5.selectbox("Format Teks WA", ["Ringkas (1 Baris HP)", "Detail (2 Baris)"])
        is_compact = wa_style.startswith("Ringkas")

        wa_tab_sd, wa_tab_cd, wa_tab_ev = st.tabs([
            "🔴 1. BC Site Down (Per Durasi)",
            "🟡 2. BC Cell Down (All Alarms)",
            "⚠️ 3. BC Summary ENVA (Per Alarm)",
        ])

        with wa_tab_sd:
            wa_sd = build_wa_site_down(b_df, b_area, b_sc, b_prio, pic_wa_info, upd_lbl, compact_mode=is_compact)
            c_l, c_r = st.columns([1.4, 3.6], vertical_alignment="center")
            c_l.link_button(
                "📲 Kirim BC Site Down ke WA",
                f"https://wa.me/?text={urllib.parse.quote(wa_sd[:3500])}",
                use_container_width=True,
                type="primary",
            )
            c_r.caption(
                f"Total {len(wa_sd):,} karakter. Klik ikon salin (pojok kanan atas kotak di bawah) untuk copy penuh ke grup WA."
            )
            st.code(wa_sd, language=None)

        with wa_tab_cd:
            wa_cd = build_wa_cell_down(b_df, b_area, b_sc, b_prio, pic_wa_info, upd_lbl, compact_mode=is_compact)
            c_l, c_r = st.columns([1.4, 3.6], vertical_alignment="center")
            c_l.link_button(
                "📲 Kirim BC Cell Down ke WA",
                f"https://wa.me/?text={urllib.parse.quote(wa_cd[:3500])}",
                use_container_width=True,
                type="primary",
            )
            c_r.caption(
                f"Total {len(wa_cd):,} karakter. Menampilkan seluruh alarm Cell Down + ENVA dalam 1 site secara ringkas."
            )
            st.code(wa_cd, language=None)

        with wa_tab_ev:
            wa_ev = build_wa_enva(enva_det, b_df, b_area, b_hub_enva, pic_wa_info, upd_lbl)
            c_l, c_r = st.columns([1.4, 3.6], vertical_alignment="center")
            c_l.link_button(
                "📲 Kirim BC ENVA ke WA",
                f"https://wa.me/?text={urllib.parse.quote(wa_ev[:3500])}",
                use_container_width=True,
                type="primary",
            )
            c_r.caption(
                f"Total {len(wa_ev):,} karakter. Dipisah per jenis alarm (MAINS FAIL, LOW BATT, INPUT POWER-OFF, GENSET FAIL/RUNNING)."
            )
            st.code(wa_ev, language=None)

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
