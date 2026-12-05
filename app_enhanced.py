import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import plotly.express as px
import plotly.graph_objects as go
from collections import Counter

# Configure page
st.set_page_config(
    page_title="HD Broadcast Monitoring System - Analytics",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
    <style>
        .metric-card {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 20px;
            border-radius: 10px;
            color: white;
            text-align: center;
        }
        .incident-type-card {
            background: #f0f2f6;
            padding: 15px;
            border-radius: 8px;
            border-left: 4px solid;
            margin: 10px 0;
        }
        .site-down { border-left-color: #ff6b6b; }
        .cell-down { border-left-color: #ffa94d; }
        .enva { border-left-color: #74c0fc; }
    </style>
""", unsafe_allow_html=True)

# SAMPLE DATA - Real dari files yang di-upload
SITE_DOWN_DATA = {
    "Pangkalan Bun": [
        {"site_id": "PBU216", "site_class": "Silver", "alarm": "Link broken", "timestamp": "2026-12-05 01:54:54"},
        {"site_id": "PBU216", "site_class": "Silver", "alarm": "Control link broken", "timestamp": "2026-12-05 01:53:02"},
        {"site_id": "NIK028", "site_class": "Bronze", "alarm": "Link broken", "timestamp": "2026-12-05 01:51:14"},
        {"site_id": "COH911", "site_class": "Silver", "alarm": "Link broken", "timestamp": "2026-12-05 01:51:13"},
        {"site_id": "UXH140", "site_class": "Bronze", "alarm": "Link broken", "timestamp": "2026-12-05 01:50:09"},
        {"site_id": "COH911", "site_class": "Silver", "alarm": "Control link broken", "timestamp": "2026-12-05 01:48:25"},
        {"site_id": "NIK028", "site_class": "Bronze", "alarm": "Control link broken", "timestamp": "2026-12-05 01:48:23"},
        {"site_id": "UXH140", "site_class": "Bronze", "alarm": "Control link broken", "timestamp": "2026-12-05 01:46:59"},
        {"site_id": "SPT006", "site_class": "Gold", "alarm": "Link broken", "timestamp": "2026-12-05 00:06:35"},
    ],
    "Ketapang": [
        {"site_id": "KTP441", "site_class": "Gold", "alarm": "ODU OFDM FAULTY", "timestamp": "2026-12-05 02:00:00"},
    ]
}

CELL_DOWN_DATA = {
    "Pangkalan Bun": [
        {"site_id": "KPA103", "site_class": "Silver", "alarm_type": "Cell interruption", "cells": 6, "timestamp": "2026-12-05 02:15:13"},
        {"site_id": "PBU216", "site_class": "Silver", "alarm_type": "Cell interruption", "cells": 6, "timestamp": "2026-12-05 01:53:32"},
        {"site_id": "COH911", "site_class": "Silver", "alarm_type": "Cell interruption", "cells": 6, "timestamp": "2026-12-05 01:48:55"},
        {"site_id": "NIK028", "site_class": "Bronze", "alarm_type": "Cell interruption", "cells": 3, "timestamp": "2026-12-05 01:48:53"},
        {"site_id": "UXH140", "site_class": "Bronze", "alarm_type": "Cell interruption", "cells": 1, "timestamp": "2026-12-05 01:47:29"},
        {"site_id": "NIK043", "site_class": "Platinum", "alarm_type": "Cell interruption", "cells": 10, "timestamp": "2026-12-04 23:47:07"},
        {"site_id": "NIK002", "site_class": "Platinum", "alarm_type": "Cell interruption", "cells": 8, "timestamp": "2026-12-04 23:47:07"},
        {"site_id": "SPT006", "site_class": "Gold", "alarm_type": "Cell interruption", "cells": 8, "timestamp": "2026-12-05 00:03:55"},
    ],
    "Ketapang": []
}

ENVA_DATA = {
    "Pangkalan Bun": [
        {"site_id": "SPT253", "site_class": "Silver", "alarm_name": "Input power-off", "timestamp": "2026-12-05 02:17:41"},
        {"site_id": "SPT004", "site_class": "Silver", "alarm_name": "LOW BATT", "timestamp": "2026-12-05 02:04:54"},
        {"site_id": "SPT074", "site_class": "Gold", "alarm_name": "MAINS FAIL", "timestamp": "2026-12-05 01:58:07"},
        {"site_id": "PBU216", "site_class": "Silver", "alarm_name": "Input power-off", "timestamp": "2026-12-05 01:53:42"},
        {"site_id": "SPT115", "site_class": "Gold", "alarm_name": "MAINS FAIL", "timestamp": "2026-12-05 01:52:46"},
        {"site_id": "COH911", "site_class": "Silver", "alarm_name": "Input power-off", "timestamp": "2026-12-05 01:49:04"},
        {"site_id": "NIK028", "site_class": "Bronze", "alarm_name": "Input power-off", "timestamp": "2026-12-05 01:49:04"},
        {"site_id": "PBU028", "site_class": "Gold", "alarm_name": "MAINS FAIL", "timestamp": "2026-12-05 01:48:10"},
        {"site_id": "SPT079", "site_class": "Silver", "alarm_name": "LOW BATT", "timestamp": "2026-12-05 01:41:09"},
        {"site_id": "SPT079", "site_class": "Silver", "alarm_name": "MAINS FAIL", "timestamp": "2026-12-05 01:39:23"},
        {"site_id": "NTH062", "site_class": "Bronze", "alarm_name": "Input power-off", "timestamp": "2026-12-04 23:33:42"},
        {"site_id": "COH035", "site_class": "Gold", "alarm_name": "Input power-off", "timestamp": "2026-12-04 22:25:27"},
        {"site_id": "COH035", "site_class": "Gold", "alarm_name": "GENSET FAIL", "timestamp": "2026-12-04 22:13:24"},
    ],
    "Ketapang": [
        {"site_id": "KTP046", "site_class": "Gold", "alarm_name": "LOW BATT", "timestamp": "2026-12-05 02:15:12"},
        {"site_id": "KTP537", "site_class": "Silver", "alarm_name": "MAINS FAIL", "timestamp": "2026-12-05 00:00:52"},
        {"site_id": "KTP070", "site_class": "Gold", "alarm_name": "MAINS FAIL", "timestamp": "2026-12-05 00:00:38"},
        {"site_id": "KTP124", "site_class": "Silver", "alarm_name": "Input power-off", "timestamp": "2026-12-04 23:53:25"},
        {"site_id": "KTP227", "site_class": "Silver", "alarm_name": "MAINS FAIL", "timestamp": "2026-12-04 23:33:24"},
        {"site_id": "KTP053", "site_class": "Gold", "alarm_name": "Input power-off", "timestamp": "2026-12-04 23:12:40"},
        {"site_id": "KTP194", "site_class": "Gold", "alarm_name": "LOW BATT", "timestamp": "2026-12-04 22:57:06"},
        {"site_id": "KTP046", "site_class": "Gold", "alarm_name": "MAINS FAIL", "timestamp": "2026-12-04 22:51:36"},
        {"site_id": "KTP019", "site_class": "Platinum", "alarm_name": "Input power-off", "timestamp": "2026-12-03 12:55:27"},
        {"site_id": "KTP021", "site_class": "Platinum", "alarm_name": "GENSET FAIL", "timestamp": "2026-12-03 08:02:42"},
    ]
}

# Main App Title
st.title("📡 HD Broadcast Monitoring System")
st.markdown("**Automated Incident Broadcasting - Kotawaringin Network Analytics**")

# Sidebar
with st.sidebar:
    st.header("⚙️ Control Panel")
    app_mode = st.radio("Select Analysis Mode", [
        "📊 Overall Dashboard",
        "🔴 Site Down Analysis", 
        "📱 Cell Down Analysis",
        "⚡ Enva Analysis",
        "📈 Statistics & Trends"
    ])

# Calculate totals
total_site_down = sum(len(v) for v in SITE_DOWN_DATA.values())
total_cell_down = sum(len(v) for v in CELL_DOWN_DATA.values())
total_enva = sum(len(v) for v in ENVA_DATA.values())
total_incidents = total_site_down + total_cell_down + total_enva

# ============================================================================
# MODE 1: OVERALL DASHBOARD
# ============================================================================
if app_mode == "📊 Overall Dashboard":
    st.header("📊 Overall Incident Summary")
    
    # Top metrics
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("🔴 Site Down", total_site_down, delta="+3 today")
    with col2:
        st.metric("📱 Cell Down", total_cell_down, delta="+8 today")
    with col3:
        st.metric("⚡ Enva Alarms", total_enva, delta="+13 today")
    with col4:
        st.metric("📊 Total Incidents", total_incidents, delta=f"+{total_site_down + total_cell_down + total_enva} today")
    
    st.divider()
    
    # Incident Type Distribution
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("📊 Incident Type Distribution")
        incident_types = {
            "Site Down": total_site_down,
            "Cell Down": total_cell_down,
            "Enva Alarms": total_enva
        }
        fig = px.pie(
            values=list(incident_types.values()),
            names=list(incident_types.keys()),
            hole=0.3,
            color_discrete_map={
                "Site Down": "#ff6b6b",
                "Cell Down": "#ffa94d",
                "Enva Alarms": "#74c0fc"
            }
        )
        st.plotly_chart(fig, use_container_width=True)
    
    with col2:
        st.subheader("🗺️ Distribution by Region")
        
        region_data = {
            "Ketapang": {
                "Site Down": len(SITE_DOWN_DATA.get("Ketapang", [])),
                "Cell Down": len(CELL_DOWN_DATA.get("Ketapang", [])),
                "Enva": len(ENVA_DATA.get("Ketapang", []))
            },
            "Pangkalan Bun": {
                "Site Down": len(SITE_DOWN_DATA.get("Pangkalan Bun", [])),
                "Cell Down": len(CELL_DOWN_DATA.get("Pangkalan Bun", [])),
                "Enva": len(ENVA_DATA.get("Pangkalan Bun", []))
            }
        }
        
        fig = go.Figure(data=[
            go.Bar(name='Site Down', x=['Ketapang', 'Pangkalan Bun'], 
                   y=[region_data["Ketapang"]["Site Down"], region_data["Pangkalan Bun"]["Site Down"]],
                   marker_color='#ff6b6b'),
            go.Bar(name='Cell Down', x=['Ketapang', 'Pangkalan Bun'],
                   y=[region_data["Ketapang"]["Cell Down"], region_data["Pangkalan Bun"]["Cell Down"]],
                   marker_color='#ffa94d'),
            go.Bar(name='Enva', x=['Ketapang', 'Pangkalan Bun'],
                   y=[region_data["Ketapang"]["Enva"], region_data["Pangkalan Bun"]["Enva"]],
                   marker_color='#74c0fc'),
        ])
        fig.update_layout(barmode='group', height=400)
        st.plotly_chart(fig, use_container_width=True)
    
    st.divider()
    
    # By Site Class
    st.subheader("🏆 Incidents by Site Class")
    
    site_classes = {}
    for data_dict in [SITE_DOWN_DATA, CELL_DOWN_DATA, ENVA_DATA]:
        for region_data in data_dict.values():
            for incident in region_data:
                site_class = incident.get("site_class", "Unknown")
                if site_class not in site_classes:
                    site_classes[site_class] = 0
                site_classes[site_class] += 1
    
    fig = px.bar(
        x=list(site_classes.keys()),
        y=list(site_classes.values()),
        labels={"x": "Site Class", "y": "Number of Incidents"},
        color=list(site_classes.keys()),
        color_discrete_map={
            "Platinum": "#ffd700",
            "Gold": "#ffb347",
            "Silver": "#c0c0c0",
            "Bronze": "#cd7f32"
        }
    )
    st.plotly_chart(fig, use_container_width=True)

# ============================================================================
# MODE 2: SITE DOWN ANALYSIS
# ============================================================================
elif app_mode == "🔴 Site Down Analysis":
    st.header("🔴 Site Down Incident Analysis")
    
    # Summary
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Total Site Down", total_site_down)
    with col2:
        st.metric("Regions Affected", len([r for r in SITE_DOWN_DATA if SITE_DOWN_DATA[r]]))
    with col3:
        st.metric("Unique Sites", len(set([inc.get("site_id") for region in SITE_DOWN_DATA.values() for inc in region])))
    
    st.divider()
    
    # By Region Tabs
    tab1, tab2 = st.tabs(["Ketapang", "Pangkalan Bun"])
    
    with tab1:
        st.subheader("Ketapang Site Down Incidents")
        ketapang_data = SITE_DOWN_DATA.get("Ketapang", [])
        
        if ketapang_data:
            df_ktp = pd.DataFrame(ketapang_data)
            
            col1, col2 = st.columns(2)
            with col1:
                st.metric("Total Incidents", len(ketapang_data))
            with col2:
                class_counts = df_ktp['site_class'].value_counts()
                st.metric("Highest Class", class_counts.index[0] if len(class_counts) > 0 else "N/A")
            
            st.write("**Incidents:**")
            for idx, incident in enumerate(ketapang_data, 1):
                st.markdown(f"""
                {idx}. **{incident['site_id']}** - {incident['site_class']}
                   - Alarm: {incident['alarm']}
                   - Time: {incident['timestamp']}
                """)
        else:
            st.info("No Site Down incidents in Ketapang")
    
    with tab2:
        st.subheader("Pangkalan Bun Site Down Incidents")
        pbn_data = SITE_DOWN_DATA.get("Pangkalan Bun", [])
        
        if pbn_data:
            df_pbn = pd.DataFrame(pbn_data)
            
            col1, col2 = st.columns(2)
            with col1:
                st.metric("Total Incidents", len(pbn_data))
            with col2:
                class_counts = df_pbn['site_class'].value_counts()
                st.metric("Highest Class", class_counts.index[0] if len(class_counts) > 0 else "N/A")
            
            st.write("**Incidents:**")
            for idx, incident in enumerate(pbn_data, 1):
                st.markdown(f"""
                {idx}. **{incident['site_id']}** - {incident['site_class']}
                   - Alarm: {incident['alarm']}
                   - Time: {incident['timestamp']}
                """)
        else:
            st.info("No Site Down incidents in Pangkalan Bun")
    
    st.divider()
    
    # Alarm Types
    st.subheader("🔍 Site Down - Alarm Types")
    
    all_site_down = []
    for region_data in SITE_DOWN_DATA.values():
        all_site_down.extend(region_data)
    
    alarm_counts = Counter([inc['alarm'] for inc in all_site_down])
    
    col1, col2 = st.columns(2)
    with col1:
        st.write("**Alarm Type Distribution:**")
        for alarm, count in sorted(alarm_counts.items(), key=lambda x: x[1], reverse=True):
            st.write(f"- {alarm}: **{count}** incidents")
    
    with col2:
        fig = px.bar(
            x=list(alarm_counts.keys()),
            y=list(alarm_counts.values()),
            labels={"x": "Alarm Type", "y": "Count"},
            color_discrete_sequence=["#ff6b6b"]
        )
        st.plotly_chart(fig, use_container_width=True)

# ============================================================================
# MODE 3: CELL DOWN ANALYSIS
# ============================================================================
elif app_mode == "📱 Cell Down Analysis":
    st.header("📱 Cell Down Incident Analysis")
    
    # Summary
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Total Cell Down", total_cell_down)
    with col2:
        all_cell_down = []
        for region_data in CELL_DOWN_DATA.values():
            all_cell_down.extend(region_data)
        total_cells = sum([inc.get('cells', 0) for inc in all_cell_down])
        st.metric("Total Cells Down", total_cells)
    with col3:
        avg_cells = total_cells / max(len(all_cell_down), 1)
        st.metric("Avg Cells/Incident", f"{avg_cells:.1f}")
    with col4:
        st.metric("Regions Affected", len([r for r in CELL_DOWN_DATA if CELL_DOWN_DATA[r]]))
    
    st.divider()
    
    # By Region
    tab1, tab2 = st.tabs(["Ketapang", "Pangkalan Bun"])
    
    with tab1:
        st.subheader("Ketapang Cell Down Incidents")
        ketapang_cell = CELL_DOWN_DATA.get("Ketapang", [])
        
        if ketapang_cell:
            st.metric("Total Incidents", len(ketapang_cell))
            st.write("**Incidents:**")
            for idx, incident in enumerate(ketapang_cell, 1):
                st.markdown(f"""
                {idx}. **{incident['site_id']}** - {incident['site_class']}
                   - Type: {incident['alarm_type']}
                   - Cells Affected: **{incident['cells']}**
                   - Time: {incident['timestamp']}
                """)
        else:
            st.info("No Cell Down incidents in Ketapang")
    
    with tab2:
        st.subheader("Pangkalan Bun Cell Down Incidents")
        pbn_cell = CELL_DOWN_DATA.get("Pangkalan Bun", [])
        
        if pbn_cell:
            st.metric("Total Incidents", len(pbn_cell))
            st.write("**Incidents:**")
            for idx, incident in enumerate(pbn_cell, 1):
                st.markdown(f"""
                {idx}. **{incident['site_id']}** - {incident['site_class']}
                   - Type: {incident['alarm_type']}
                   - Cells Affected: **{incident['cells']}**
                   - Time: {incident['timestamp']}
                """)
        else:
            st.info("No Cell Down incidents in Pangkalan Bun")
    
    st.divider()
    
    # Statistics
    st.subheader("📊 Cell Down Statistics")
    
    all_cell_down = []
    for region_data in CELL_DOWN_DATA.values():
        all_cell_down.extend(region_data)
    
    if all_cell_down:
        df_cells = pd.DataFrame(all_cell_down)
        
        col1, col2, col3 = st.columns(3)
        with col1:
            st.write("**By Site Class:**")
            class_dist = df_cells['site_class'].value_counts()
            for site_class, count in class_dist.items():
                st.write(f"- {site_class}: {count}")
        
        with col2:
            st.write("**Cells Affected Range:**")
            st.write(f"- Min: {df_cells['cells'].min()} cells")
            st.write(f"- Max: {df_cells['cells'].max()} cells")
            st.write(f"- Avg: {df_cells['cells'].mean():.1f} cells")
        
        with col3:
            st.write("**Most Impacted Site:**")
            site_impact = df_cells.groupby('site_id')['cells'].sum().sort_values(ascending=False)
            if len(site_impact) > 0:
                st.write(f"**{site_impact.index[0]}**: {site_impact.iloc[0]} cells down")
        
        # Chart
        fig = px.bar(
            df_cells.sort_values('cells', ascending=False),
            x='site_id',
            y='cells',
            color='site_class',
            title="Cells Down by Site",
            labels={"site_id": "Site ID", "cells": "Number of Cells"},
            color_discrete_map={
                "Platinum": "#ffd700",
                "Gold": "#ffb347",
                "Silver": "#c0c0c0",
                "Bronze": "#cd7f32"
            }
        )
        st.plotly_chart(fig, use_container_width=True)

# ============================================================================
# MODE 4: ENVA ANALYSIS
# ============================================================================
elif app_mode == "⚡ Enva Analysis":
    st.header("⚡ Environmental Alarms (Enva) Analysis")
    
    # Summary
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Total Enva Alarms", total_enva)
    with col2:
        all_enva = []
        for region_data in ENVA_DATA.values():
            all_enva.extend(region_data)
        unique_alarms = len(set([inc['alarm_name'] for inc in all_enva]))
        st.metric("Unique Alarm Types", unique_alarms)
    with col3:
        st.metric("Regions", len([r for r in ENVA_DATA if ENVA_DATA[r]]))
    
    st.divider()
    
    # By Region
    tab1, tab2 = st.tabs(["Ketapang", "Pangkalan Bun"])
    
    with tab1:
        st.subheader("Ketapang Enva Alarms")
        ketapang_enva = ENVA_DATA.get("Ketapang", [])
        
        if ketapang_enva:
            df_ktp_enva = pd.DataFrame(ketapang_enva)
            
            col1, col2 = st.columns(2)
            with col1:
                st.metric("Total Alarms", len(ketapang_enva))
            with col2:
                alarm_types = df_ktp_enva['alarm_name'].nunique()
                st.metric("Alarm Types", alarm_types)
            
            st.write("**Alarms by Type:**")
            alarm_dist = df_ktp_enva['alarm_name'].value_counts()
            for alarm, count in alarm_dist.items():
                st.write(f"- **{alarm}**: {count} alarms")
            
            st.write("**Detailed List:**")
            for idx, incident in enumerate(ketapang_enva, 1):
                st.markdown(f"""
                {idx}. **{incident['site_id']}** - {incident['site_class']}
                   - Alarm: {incident['alarm_name']}
                   - Time: {incident['timestamp']}
                """)
        else:
            st.info("No Enva alarms in Ketapang")
    
    with tab2:
        st.subheader("Pangkalan Bun Enva Alarms")
        pbn_enva = ENVA_DATA.get("Pangkalan Bun", [])
        
        if pbn_enva:
            df_pbn_enva = pd.DataFrame(pbn_enva)
            
            col1, col2 = st.columns(2)
            with col1:
                st.metric("Total Alarms", len(pbn_enva))
            with col2:
                alarm_types = df_pbn_enva['alarm_name'].nunique()
                st.metric("Alarm Types", alarm_types)
            
            st.write("**Alarms by Type:**")
            alarm_dist = df_pbn_enva['alarm_name'].value_counts()
            for alarm, count in alarm_dist.items():
                st.write(f"- **{alarm}**: {count} alarms")
            
            st.write("**Detailed List:**")
            for idx, incident in enumerate(pbn_enva, 1):
                st.markdown(f"""
                {idx}. **{incident['site_id']}** - {incident['site_class']}
                   - Alarm: {incident['alarm_name']}
                   - Time: {incident['timestamp']}
                """)
        else:
            st.info("No Enva alarms in Pangkalan Bun")
    
    st.divider()
    
    # Enva Types Analysis
    st.subheader("🔍 Enva Alarm Types Breakdown")
    
    all_enva = []
    for region_data in ENVA_DATA.values():
        all_enva.extend(region_data)
    
    alarm_counter = Counter([inc['alarm_name'] for inc in all_enva])
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.write("**All Enva Alarm Types:**")
        enva_types = {
            "🔌 Input power-off": alarm_counter.get("Input power-off", 0),
            "🔋 LOW BATT": alarm_counter.get("LOW BATT", 0),
            "⚡ MAINS FAIL": alarm_counter.get("MAINS FAIL", 0),
            "🔄 GENSET RUNNING": alarm_counter.get("GENSET RUNNING", 0),
            "❌ GENSET FAIL": alarm_counter.get("GENSET FAIL", 0),
            "⚠️ NOT_MAINS FAIL": alarm_counter.get("NOT_MAINS FAIL", 0),
        }
        
        for alarm_type, count in enva_types.items():
            if count > 0:
                st.write(f"{alarm_type}: **{count}**")
    
    with col2:
        fig = px.pie(
            values=list(alarm_counter.values()),
            names=list(alarm_counter.keys()),
            title="Enva Alarm Distribution",
            color_discrete_sequence=px.colors.sequential.Blues
        )
        st.plotly_chart(fig, use_container_width=True)

# ============================================================================
# MODE 5: STATISTICS & TRENDS
# ============================================================================
elif app_mode == "📈 Statistics & Trends":
    st.header("📈 Statistics & Trends")
    
    # Overall Stats
    st.subheader("📊 Overall Statistics")
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        pct_site_down = (total_site_down / total_incidents * 100) if total_incidents > 0 else 0
        st.metric("Site Down %", f"{pct_site_down:.1f}%")
    
    with col2:
        pct_cell_down = (total_cell_down / total_incidents * 100) if total_incidents > 0 else 0
        st.metric("Cell Down %", f"{pct_cell_down:.1f}%")
    
    with col3:
        pct_enva = (total_enva / total_incidents * 100) if total_incidents > 0 else 0
        st.metric("Enva %", f"{pct_enva:.1f}%")
    
    with col4:
        avg_per_region = total_incidents / 2  # 2 regions
        st.metric("Avg per Region", f"{avg_per_region:.1f}")
    
    st.divider()
    
    # Regional Comparison
    st.subheader("🗺️ Regional Comparison")
    
    region_summary = {
        "Ketapang": {
            "Site Down": len(SITE_DOWN_DATA.get("Ketapang", [])),
            "Cell Down": len(CELL_DOWN_DATA.get("Ketapang", [])),
            "Enva": len(ENVA_DATA.get("Ketapang", []))
        },
        "Pangkalan Bun": {
            "Site Down": len(SITE_DOWN_DATA.get("Pangkalan Bun", [])),
            "Cell Down": len(CELL_DOWN_DATA.get("Pangkalan Bun", [])),
            "Enva": len(ENVA_DATA.get("Pangkalan Bun", []))
        }
    }
    
    df_region = pd.DataFrame(region_summary).T
    st.dataframe(df_region, use_container_width=True)
    
    col1, col2 = st.columns(2)
    
    with col1:
        ktp_total = sum(region_summary["Ketapang"].values())
        pbn_total = sum(region_summary["Pangkalan Bun"].values())
        
        fig = px.bar(
            x=["Ketapang", "Pangkalan Bun"],
            y=[ktp_total, pbn_total],
            labels={"x": "Region", "y": "Total Incidents"},
            color_discrete_sequence=["#667eea"]
        )
        st.plotly_chart(fig, use_container_width=True)
    
    with col2:
        fig = px.bar(df_region, barmode='group', title="Incident Types by Region")
        st.plotly_chart(fig, use_container_width=True)
    
    st.divider()
    
    # Site Class Distribution
    st.subheader("🏆 By Site Class")
    
    all_incidents = []
    for data_dict in [SITE_DOWN_DATA, CELL_DOWN_DATA, ENVA_DATA]:
        for region_data in data_dict.values():
            all_incidents.extend(region_data)
    
    df_all = pd.DataFrame(all_incidents)
    class_dist = df_all['site_class'].value_counts()
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.write("**Incidents by Site Class:**")
        for site_class, count in class_dist.items():
            percentage = (count / len(all_incidents) * 100)
            st.write(f"- {site_class}: **{count}** ({percentage:.1f}%)")
    
    with col2:
        fig = px.pie(
            values=class_dist.values,
            names=class_dist.index,
            color_discrete_map={
                "Platinum": "#ffd700",
                "Gold": "#ffb347",
                "Silver": "#c0c0c0",
                "Bronze": "#cd7f32"
            }
        )
        st.plotly_chart(fig, use_container_width=True)
    
    st.divider()
    
    # Detailed Statistics
    st.subheader("📋 Detailed Breakdown")
    
    tab1, tab2, tab3 = st.tabs(["Incident Types", "Site Class", "Alarms"])
    
    with tab1:
        st.write("**Incident Type Breakdown:**")
        summary_data = {
            "Incident Type": ["Site Down", "Cell Down", "Enva"],
            "Count": [total_site_down, total_cell_down, total_enva],
            "Percentage": [
                f"{total_site_down/total_incidents*100:.1f}%" if total_incidents > 0 else "0%",
                f"{total_cell_down/total_incidents*100:.1f}%" if total_incidents > 0 else "0%",
                f"{total_enva/total_incidents*100:.1f}%" if total_incidents > 0 else "0%"
            ]
        }
        st.dataframe(pd.DataFrame(summary_data), use_container_width=True)
    
    with tab2:
        st.write("**Site Class Breakdown:**")
        class_summary = []
        for site_class in ["Platinum", "Gold", "Silver", "Bronze"]:
            count = len([inc for inc in all_incidents if inc.get('site_class') == site_class])
            if count > 0:
                class_summary.append({
                    "Site Class": site_class,
                    "Count": count,
                    "Percentage": f"{count/len(all_incidents)*100:.1f}%"
                })
        st.dataframe(pd.DataFrame(class_summary), use_container_width=True)
    
    with tab3:
        st.write("**Most Common Issues:**")
        
        all_alarms = []
        for data_dict in [SITE_DOWN_DATA, CELL_DOWN_DATA]:
            for region_data in data_dict.values():
                for inc in region_data:
                    if 'alarm' in inc:
                        all_alarms.append(inc['alarm'])
                    elif 'alarm_type' in inc:
                        all_alarms.append(inc['alarm_type'])
        
        for data_dict in [ENVA_DATA]:
            for region_data in data_dict.values():
                for inc in region_data:
                    if 'alarm_name' in inc:
                        all_alarms.append(inc['alarm_name'])
        
        alarm_dist = Counter(all_alarms)
        alarm_data = []
        for alarm, count in sorted(alarm_dist.items(), key=lambda x: x[1], reverse=True):
            alarm_data.append({"Alarm": alarm, "Count": count})
        
        st.dataframe(pd.DataFrame(alarm_data), use_container_width=True)

# Footer
st.divider()
st.markdown("""
---
**HD Broadcast Monitoring System v1.0**
- 📊 Real data dari Kotawaringin Network monitoring
- 🔴 Site Down: Link & Control issues
- 📱 Cell Down: Multiple cells interruption
- ⚡ Enva: Power, Battery, Genset issues
- 📈 Last Update: 2026-12-05
""")
