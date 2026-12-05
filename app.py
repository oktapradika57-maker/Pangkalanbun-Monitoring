import urllib.parse
from datetime import datetime, timedelta, timezone
import pandas as pd
import plotly.express as px
import streamlit as st
import gspread
from google.oauth2.service_account import Credentials

st.set_page_config(
    page_title="BC HD Monitoring - NOP Pangkalan Bun",
    page_icon="📡",
    layout="wide"
)

WIB = timezone(timedelta(hours=7))

# --- KONEKSI GOOGLE SHEETS ---
@st.cache_resource
def get_gsheet():
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_info(
        st.secrets["gcp_service_account"], scopes=scopes
    )
    client = gspread.authorize(creds)
    return client.open_by_url(st.secrets["gsheets"]["spreadsheet_url"])


def read_tab(sh, tab_name):
    ws = sh.worksheet(tab_name)
    data = ws.get_all_records()
    return pd.DataFrame(data)


def write_tab_overwrite(sh, tab_name, df):
    ws = sh.worksheet(tab_name)
    ws.clear()
    df_clean = df.fillna("").astype(str)
    ws.update([df_clean.columns.tolist()] + df_clean.values.tolist())


def append_tab_rows(sh, tab_name, df):
    ws = sh.worksheet(tab_name)
    df_clean = df.fillna("").astype(str)
    ws.append_rows(df_clean.values.tolist(), value_input_option="USER_ENTERED")


# --- PARSER & CORRELATION ENGINE ---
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

    for f in uploaded_files:
        area, cat = detect_file_meta(f.name)
        df = pd.read_excel(f)
        df["Site ID"] = df["Site ID"].astype(str).str.strip()
        df["First Occurred On"] = pd.to_datetime(df["First Occurred On"], errors="coerce")
        df["Area_File"] = area
        if cat == "Site Down":
            sd_list.append(df)
        elif cat == "Cell Down":
            cd_list.append(df)
        elif cat == "Enva":
            ev_list.append(df)

    sd = pd.concat(sd_list, ignore_index=True) if sd_list else pd.DataFrame(columns=["Site ID", "First Occurred On", "Alarm Source", "Alarm Name", "Area_File"])
    cd = pd.concat(cd_list, ignore_index=True) if cd_list else pd.DataFrame(columns=["Site ID", "First Occurred On", "Alarm Source", "Alarm Name", "Area_File"])
    ev = pd.concat(ev_list, ignore_index=True) if ev_list else pd.DataFrame(columns=["Site ID", "First Occurred On", "Alarm Source", "Alarm Name", "Area_File"])

    now_wib = datetime.now(WIB).replace(tzinfo=None)
    update_ts = now_wib.strftime("%Y-%m-%d %H:%M:%S")
    update_date = now_wib.strftime("%Y-%m-%d")

    all_sites = sorted(set(sd["Site ID"]) | set(cd["Site ID"]) | set(ev["Site ID"]))
    prev_map = {}
    if not prev_active_df.empty and "Site_ID" in prev_active_df.columns:
        prev_map = prev_active_df.set_index("Site_ID")[["RCA", "Detail_Problem"]].to_dict("index")

    rows = []
    for sid in all_sites:
        s_sd = sd[sd["Site ID"] == sid]
        s_cd = cd[cd["Site ID"] == sid]
        s_ev = ev[ev["Site ID"] == sid]

        if len(s_sd) > 0:
            service = "Site Down"
            down_time = s_sd["First Occurred On"].min()
            area = s_sd["Area_File"].iloc[0]
        elif len(s_cd) > 0:
            service = "Cell Down"
            down_time = s_cd["First Occurred On"].min()
            area = s_cd["Area_File"].iloc[0]
        else:
            service = "Enva Only"
            down_time = s_ev["First Occurred On"].min()
            area = s_ev["Area_File"].iloc[0]

        dur_hrs = round((now_wib - down_time).total_seconds() / 3600.0, 2) if pd.notna(down_time) else 0.0
        sd_alarms = "; ".join(sorted(s_sd["Alarm Name"].dropna().unique()))
        # Cell Down: tampilkan SEMUA alarm per 1 site (jenis alarm + jumlah cell)
        cd_alarms = "; ".join(
            [f"{k} ({v}x)" for k, v in s_cd.groupby("Alarm Name").size().to_dict().items()]
        ) if len(s_cd) > 0 else ""
        ev_alarms = "; ".join(sorted(s_ev["Alarm Name"].dropna().unique()))

        parts = []
        if sd_alarms:
            parts.append(f"[SD] {sd_alarms}")
        if cd_alarms:
            parts.append(f"[CD] {cd_alarms}")
        if ev_alarms:
            parts.append(f"[ENVA] {ev_alarms}")
        all_combined = " | ".join(parts)

        # Auto-carry-over remark dari jam sebelumnya jika masih down
        prev_rec = prev_map.get(sid, {})
        auto_rca = "Power" if ev_alarms else ("Radio" if service == "Cell Down" else "Cek Power/Trans")
        rca = prev_rec.get("RCA") if prev_rec.get("RCA") not in [None, "", "-"] else auto_rca
        detail = prev_rec.get("Detail_Problem", "")

        rows.append({
            "Update_Timestamp": update_ts,
            "Update_Date": update_date,
            "Area": area,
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
        })

    res = pd.DataFrame(rows)
    if not master_df.empty:
        master_df["Site_ID"] = master_df["Site_ID"].astype(str).str.strip()
        m_cols = [
            "Site_ID", "Site_Name", "Sub_Cluster", "FME_Name",
            "PIC_Wali_Site_L1", "HP_PIC_Wali_Site_L1", "Priority",
            "Priority_Site_Category", "Site_Class", "Main_Power", "Main_Transport"
        ]
        avail_cols = [c for c in m_cols if c in master_df.columns]
        res = res.merge(master_df[avail_cols].drop_duplicates("Site_ID"), on="Site_ID", how="left")
        res.rename(columns={
            "FME_Name": "PIC_FME",
            "PIC_Wali_Site_L1": "PIC_Wali_L1",
            "HP_PIC_Wali_Site_L1": "HP_PIC",
        }, inplace=True)

    for col in ["Site_Name", "Sub_Cluster", "PIC_FME", "PIC_Wali_L1", "HP_PIC",
                "Priority", "Priority_Site_Category", "Site_Class", "Main_Power", "Main_Transport"]:
        if col not in res.columns:
            res[col] = "UNMAPPED"
        res[col] = res[col].fillna("UNMAPPED")

    ordered_cols = [
        "Update_Timestamp", "Update_Date", "Area", "Site_ID", "Site_Name",
        "Sub_Cluster", "PIC_FME", "PIC_Wali_L1", "HP_PIC", "Service_Status",
        "Down_Time", "Duration_Hours", "Status_Ticket", "Priority",
        "Priority_Site_Category", "Site_Class", "Main_Power", "Main_Transport",
        "SD_Alarms", "CD_Alarms_All", "CD_Cell_Count", "Enva_Alarms",
        "All_Alarms_Combined", "RCA", "Detail_Problem", "HD_User"
    ]
    return res[ordered_cols], update_ts, update_date


def build_wa_broadcast(df, area_filter, service_filter, sub_cluster_filter, hd_user):
    sub = df.copy()
    if area_filter != "SEMUA AREA":
        sub = sub[sub["Area"] == area_filter]
    if service_filter != "SEMUA SERVICE":
        sub = sub[sub["Service_Status"] == service_filter]
    if sub_cluster_filter != "SEMUA SUB CLUSTER":
        sub = sub[sub["Sub_Cluster"] == sub_cluster_filter]

    ts = sub["Update_Timestamp"].iloc[0] if not sub.empty else datetime.now(WIB).strftime("%Y-%m-%d %H:%M")
    sd_cnt = len(sub[sub["Service_Status"] == "Site Down"])
    cd_cnt = len(sub[sub["Service_Status"] == "Cell Down"])
    ev_cnt = len(sub[sub["Service_Status"] == "Enva Only"])
    p1_cnt = len(sub[(sub["Service_Status"] != "Enva Only") & (sub["Priority"] == "P1")])
    p2_cnt = len(sub[(sub["Service_Status"] != "Enva Only") & (sub["Priority"] == "P2")])
    p3_cnt = len(sub[(sub["Service_Status"] != "Enva Only") & (sub["Priority"] == "P3")])

    lines = [
        f"🚨 *NETWORK MONITORING UPDATE - {area_filter}* 🚨",
        f"⏰ Update : {ts} WIB | 👤 HD : {hd_user}",
        f"📊 *SUMMARY* : Site Down: *{sd_cnt}* | Cell Down: *{cd_cnt}* | Enva Only: *{ev_cnt}*",
        f"🎯 *PRIORITY (SD+CD)* : P1: *{p1_cnt}* | P2: *{p2_cnt}* | P3: *{p3_cnt}*",
        ""
    ]

    prio_rank = {"P1": 1, "P2": 2, "P3": 3, "UNMAPPED": 4}
    sub["p_rank"] = sub["Priority"].map(prio_rank).fillna(5)
    sub = sub.sort_values(["Service_Status", "p_rank", "Duration_Hours"], ascending=[False, True, False])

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


# --- UI UTAMA ---
st.title("📡 Helpdesk Auto-Broadcast & Network Monitoring")
st.caption("NOP Pangkalan Bun (Kotawaringin Raya & Ketapang) — Terhubung ke Google Sheets")

sh = get_gsheet()
master_df = read_tab(sh, "Master_Site")
prev_active_df = read_tab(sh, "Active_Monitoring")

with st.sidebar:
    st.header("⚙️ Kontrol Tim HD")
    hd_user = st.selectbox("Pilih Petugas HD", ["HD 1", "HD 2", "HD 3", "HD 4"])
    st.divider()
    st.subheader("🔄 Sync Master Data (886 Site)")
    master_upload = st.file_uploader("Upload Pangkalan Bun Network Monitoring.xlsx", type=["xlsx"])
    if master_upload and st.button("Sync ke Tab Master_Site"):
        xls = pd.ExcelFile(master_upload)
        m1 = pd.read_excel(xls, sheet_name="Master Data Kotawaringin", header=1).assign(Area="KOTAWARINGIN RAYA")
        m2 = pd.read_excel(xls, sheet_name="Master Data Ketapang", header=1).assign(Area="KETAPANG")
        m_all = pd.concat([m1, m2], ignore_index=True)
        m_all = m_all.rename(columns={
            "Site ID": "Site_ID", "Site Name": "Site_Name", "Sub Cluster": "Sub_Cluster",
            "FME Name": "FME_Name", "PIC Wali Site L1": "PIC_Wali_Site_L1",
            "HP PIC Wali Site L1": "HP_PIC_Wali_Site_L1", "Site Class": "Site_Class",
            "Priority Site Category": "Priority_Site_Category", "Main Power": "Main_Power",
            "Main Transport": "Main_Transport", "Tower Holder": "Tower_Holder"
        })
        cols_keep = [
            "Site_ID", "Site_Name", "Area", "Sub_Cluster", "FME_Name", "PIC_Wali_Site_L1",
            "HP_PIC_Wali_Site_L1", "Site_Class", "Simpul", "BCP", "Priority_Site_Category",
            "Priority", "Main_Power", "Main_Transport", "Tower_Holder"
        ]
        write_tab_overwrite(sh, "Master_Site", m_all[cols_keep])
        st.success(f"Berhasil sync {len(m_all)} site ke Master_Site!")
        st.rerun()

tab_upload, tab_dash, tab_bc, tab_hist = st.tabs([
    "1️⃣ Upload & Edit Remark", "2️⃣ Dashboard Live", "3️⃣ Auto-Broadcast WA", "4️⃣ History Down/Up"
])

with tab_upload:
    st.subheader("Drop 6 File Alarm Sekaligus (Site Down, Cell Down, Enva)")
    files = st.file_uploader(
        "Drag & drop file Excel tarikan terbaru di sini",
        type=["xlsx"],
        accept_multiple_files=True
    )

    if files:
        corr_df, upd_ts, upd_date = correlate_alarms(files, master_df, prev_active_df, hd_user)
        st.session_state["draft_df"] = corr_df
        st.session_state["upd_ts"] = upd_ts
        st.session_state["upd_date"] = upd_date

    active_work_df = st.session_state.get("draft_df", prev_active_df)

    if not active_work_df.empty:
        col_f1, col_f2 = st.columns(2)
        f_area = col_f1.selectbox("Filter Area (Edit)", ["SEMUA", "KOTAWARINGIN RAYA", "KETAPANG"])
        f_svc = col_f2.selectbox("Filter Service (Edit)", ["Site Down", "Cell Down", "Enva Only", "SEMUA"])

        view_df = active_work_df.copy()
        if f_area != "SEMUA":
            view_df = view_df[view_df["Area"] == f_area]
        if f_svc != "SEMUA":
            view_df = view_df[view_df["Service_Status"] == f_svc]

        edited_df = st.data_editor(
            view_df,
            use_container_width=True,
            num_rows="fixed",
            column_config={
                "RCA": st.column_config.SelectboxColumn(
                    "RCA", options=["Power", "Transmission", "Radio", "3rd Party", "Others", "Cek Power/Trans"]
                ),
                "Detail_Problem": st.column_config.TextColumn("Detail Problem (Remark HD)", width="large"),
                "All_Alarms_Combined": st.column_config.TextColumn("All Alarms (1 Site)", width="large"),
            },
            disabled=[c for c in view_df.columns if c not in ["RCA", "Detail_Problem"]],
            key="editor_alarm"
        )

        if st.button("💾 Save ke Google Sheets & Update History Down/Up", type="primary"):
            # Merge hasil edit kembali ke dataframe penuh
            full_df = active_work_df.copy()
            full_df.set_index("Site_ID", inplace=True)
            ed_idx = edited_df.set_index("Site_ID")
            full_df.loc[ed_idx.index, ["RCA", "Detail_Problem"]] = ed_idx[["RCA", "Detail_Problem"]]
            full_df.reset_index(inplace=True)

            # 1. Simpan Active_Monitoring
            write_tab_overwrite(sh, "Active_Monitoring", full_df)

            # 2. Catat Recovery (Site sebelumnya OPEN tapi sekarang hilang = UP!)
            now_str = st.session_state.get("upd_ts", datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S"))
            now_dt = st.session_state.get("upd_date", datetime.now(WIB).strftime("%Y-%m-%d"))
            hist_rows = []
            prev_ids = set(prev_active_df["Site_ID"]) if not prev_active_df.empty else set()
            curr_ids = set(full_df["Site_ID"])
            recovered_ids = prev_ids - curr_ids

            if recovered_ids and not prev_active_df.empty:
                rec_df = prev_active_df[prev_active_df["Site_ID"].isin(recovered_ids)]
                for _, r in rec_df.iterrows():
                    d_start = pd.to_datetime(r["Down_Time"], errors="coerce")
                    d_end = pd.to_datetime(now_str)
                    dur_final = round((d_end - d_start).total_seconds() / 3600.0, 2) if pd.notna(d_start) else r["Duration_Hours"]
                    hist_rows.append({
                        "Incident_ID": f"INC-{now_dt.replace('-', '')}-{r['Site_ID']}",
                        "Date_Log": now_dt, "Area": r["Area"], "Site_ID": r["Site_ID"],
                        "Site_Name": r["Site_Name"], "Sub_Cluster": r["Sub_Cluster"],
                        "PIC_FME": r["PIC_FME"], "Service_Status": r["Service_Status"],
                        "Priority": r["Priority"], "Priority_Site_Category": r["Priority_Site_Category"],
                        "Down_Time": r["Down_Time"], "Up_Time": now_str,
                        "Duration_Hours": dur_final, "Status_Ticket": "CLOSED / UP",
                        "All_Alarms_Combined": r["All_Alarms_Combined"], "RCA": r["RCA"],
                        "Detail_Problem": r["Detail_Problem"], "Last_Updated_At": now_str, "HD_User": hd_user
                    })

            # Append tiket OPEN terbaru (Site Down & Cell Down) ke History_Log
            for _, r in full_df[full_df["Service_Status"].isin(["Site Down", "Cell Down"])].iterrows():
                hist_rows.append({
                    "Incident_ID": f"INC-{now_dt.replace('-', '')}-{r['Site_ID']}",
                    "Date_Log": now_dt, "Area": r["Area"], "Site_ID": r["Site_ID"],
                    "Site_Name": r["Site_Name"], "Sub_Cluster": r["Sub_Cluster"],
                    "PIC_FME": r["PIC_FME"], "Service_Status": r["Service_Status"],
                    "Priority": r["Priority"], "Priority_Site_Category": r["Priority_Site_Category"],
                    "Down_Time": r["Down_Time"], "Up_Time": "-",
                    "Duration_Hours": r["Duration_Hours"], "Status_Ticket": "OPEN",
                    "All_Alarms_Combined": r["All_Alarms_Combined"], "RCA": r["RCA"],
                    "Detail_Problem": r["Detail_Problem"], "Last_Updated_At": now_str, "HD_User": hd_user
                })
            if hist_rows:
                append_tab_rows(sh, "History_Log", pd.DataFrame(hist_rows))

            # 3. Append Snapshot_History per Area
            snap_rows = []
            for area_val in ["KOTAWARINGIN RAYA", "KETAPANG"]:
                a_df = full_df[full_df["Area"] == area_val]
                sd_cd = a_df[a_df["Service_Status"].isin(["Site Down", "Cell Down"])]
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
                    "Duration_GT_12H": len(sd_cd[pd.to_numeric(sd_cd["Duration_Hours"], errors="coerce") >= 12]),
                    "Duration_LT_12H": len(sd_cd[pd.to_numeric(sd_cd["Duration_Hours"], errors="coerce") < 12]),
                    "RCA_Power": len(sd_cd[sd_cd["RCA"] == "Power"]),
                    "RCA_Transmission": len(sd_cd[sd_cd["RCA"] == "Transmission"]),
                    "RCA_Radio": len(sd_cd[sd_cd["RCA"] == "Radio"]),
                    "RCA_3rdParty": len(sd_cd[sd_cd["RCA"] == "3rd Party"]),
                    "RCA_Others": len(sd_cd[~sd_cd["RCA"].isin(["Power", "Transmission", "Radio", "3rd Party"])]),
                })
            append_tab_rows(sh, "Snapshot_History", pd.DataFrame(snap_rows))
            st.session_state["draft_df"] = full_df
            st.success(f"Tersimpan! {len(recovered_ids)} site tercatat CLOSED/UP, snapshot jam {now_str} berhasil direkam.")

with tab_dash:
    d_df = st.session_state.get("draft_df", prev_active_df)
    if not d_df.empty:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("🔴 Site Down", len(d_df[d_df["Service_Status"] == "Site Down"]))
        c2.metric("🟡 Pure Cell Down", len(d_df[d_df["Service_Status"] == "Cell Down"]))
        c3.metric("⚡ Enva Only", len(d_df[d_df["Service_Status"] == "Enva Only"]))
        c4.metric("🔥 Priority P1 (SD+CD)", len(d_df[(d_df["Service_Status"] != "Enva Only") & (d_df["Priority"] == "P1")]))

        sd_cd_df = d_df[d_df["Service_Status"].isin(["Site Down", "Cell Down"])]
        g1, g2 = st.columns(2)
        with g1:
            fig1 = px.histogram(sd_cd_df, x="Sub_Cluster", color="Priority", barmode="group", title="Distribusi SD+CD per Sub Cluster & Priority")
            st.plotly_chart(fig1, use_container_width=True)
        with g2:
            fig2 = px.pie(sd_cd_df, names="RCA", title="Proporsi RCA (Site Down + Cell Down)", hole=0.4)
            st.plotly_chart(fig2, use_container_width=True)

with tab_bc:
    b_df = st.session_state.get("draft_df", prev_active_df)
    if not b_df.empty:
        bc1, bc2, bc3 = st.columns(3)
        b_area = bc1.selectbox("Area BC", ["SEMUA AREA", "KOTAWARINGIN RAYA", "KETAPANG"])
        b_svc = bc2.selectbox("Service BC", ["SEMUA SERVICE", "Site Down", "Cell Down", "Enva Only"])
        sub_clusters = ["SEMUA SUB CLUSTER"] + sorted(b_df["Sub_Cluster"].dropna().unique().tolist())
        b_sc = bc3.selectbox("Sub Cluster BC", sub_clusters)

        wa_text = build_wa_broadcast(b_df, b_area, b_svc, b_sc, hd_user)
        st.text_area("Preview Teks Broadcast WhatsApp (Klik ikon copy di pojok kanan kode di bawah)", wa_text, height=380)
        st.code(wa_text, language=None)
        wa_link = f"https://wa.me/?text={urllib.parse.quote(wa_text)}"
        st.link_button("📲 Buka Langsung di WhatsApp", wa_link)

with tab_hist:
    hist_df = read_tab(sh, "History_Log")
    st.subheader("Riwayat Insiden (Down Time, Up Time & Durasi)")
    if not hist_df.empty:
        search_site = st.text_input("Cari Site ID (contoh: NIK004, KTP019)")
        if search_site:
            hist_df = hist_df[hist_df["Site_ID"].str.contains(search_site.upper(), na=False)]
        st.dataframe(hist_df, use_container_width=True)
