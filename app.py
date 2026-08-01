import streamlit as st
import requests
import pandas as pd
import pydeck as pdk
import plotly.express as px

# Configuration
st.set_page_config(page_title="日本の地震データ分析ダッシュボード", page_icon="🌍", layout="wide")

@st.cache_data(ttl=300)
def fetch_earthquake_data():
    # P2PQuake APIのlimit最大値は100のため100件取得
    url = "https://api.p2pquake.net/v2/history?codes=551&limit=100"
    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            return response.json()
        else:
            st.error("データの取得に失敗しました。")
            return []
    except Exception as e:
        st.error(f"データの取得中にエラーが発生しました: {e}")
        return []

def parse_data(data):
    records = []
    # Map P2PQuake maxScale to Shindo string
    scale_map = {
        10: "1",
        20: "2",
        30: "3",
        40: "4",
        45: "5弱",
        50: "5強",
        55: "6弱",
        60: "6強",
        70: "7"
    }
    
    for item in data:
        try:
            eq = item.get("earthquake", {})
            hypo = eq.get("hypocenter", {})
            
            time = eq.get("time", "")
            if not time:
                continue
                
            name = hypo.get("name", "不明")
            lat = hypo.get("latitude", -200)
            lon = hypo.get("longitude", -200)
            depth = hypo.get("depth", 0)
            mag = hypo.get("magnitude", 0)
            max_scale_val = eq.get("maxScale", -1)
            
            max_scale_str = scale_map.get(max_scale_val, "不明")
            
            # Skip invalid coordinates
            if lat == -200 or lon == -200 or lat is None or lon is None:
                continue
                
            # If coordinates are -1.0 or 0.0 (could happen when hypocenter is unknown)
            if lat <= -90 or lat >= 90 or lon <= -180 or lon >= 180:
                continue
                
            records.append({
                "発生日時": pd.to_datetime(time),
                "震央地名": name,
                "緯度": lat,
                "経度": lon,
                "深さ(km)": depth,
                "マグニチュード": mag,
                "最大震度": max_scale_str,
                "最大震度(数値)": max_scale_val
            })
        except Exception as e:
            continue
            
    df = pd.DataFrame(records)
    return df

def main():
    st.title("🌍 地震データ分析ダッシュボード")
    st.markdown("P2PQuake APIを利用して、直近の地震情報を表示・分析します。")
    st.caption("※補足: APIの仕様上、取得・表示できるデータは**最新の100件**までとなります。左側の期間フィルターはこの100件の範囲内で機能します。")

    with st.spinner("地震データを取得中..."):
        raw_data = fetch_earthquake_data()
        
    if not raw_data:
        st.warning("表示できるデータがありません。")
        return

    df = parse_data(raw_data)
    
    if df.empty:
        st.warning("解析可能なデータがありませんでした。")
        return
        
    # Sidebar filters
    st.sidebar.header("フィルター設定")
    
    # 期間フィルター
    min_date = df["発生日時"].min().date()
    max_date = df["発生日時"].max().date()
    
    selected_dates = st.sidebar.date_input(
        "表示期間",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date
    )
    
    min_mag = st.sidebar.slider("最小マグニチュード", 0.0, 9.0, 1.0, 0.1)
    
    # Scale filter mapping
    scale_options = ["すべて", "1", "2", "3", "4", "5弱", "5強", "6弱", "6強", "7"]
    min_scale = st.sidebar.selectbox("最小震度", scale_options)
    
    # Filter DataFrame
    filtered_df = df.copy()
    
    if len(selected_dates) == 2:
        start_date, end_date = selected_dates
        filtered_df = filtered_df[(filtered_df["発生日時"].dt.date >= start_date) & (filtered_df["発生日時"].dt.date <= end_date)]
    elif len(selected_dates) == 1:
        start_date = selected_dates[0]
        filtered_df = filtered_df[filtered_df["発生日時"].dt.date == start_date]
        
    filtered_df = filtered_df[filtered_df["マグニチュード"] >= min_mag]
    if min_scale != "すべて":
        scale_val_map = {"1": 10, "2": 20, "3": 30, "4": 40, "5弱": 45, "5強": 50, "6弱": 55, "6強": 60, "7": 70}
        filtered_df = filtered_df[filtered_df["最大震度(数値)"] >= scale_val_map[min_scale]]
        
    st.write("---")
    
    if filtered_df.empty:
        st.info("条件に一致する地震データがありません。")
        return
        
    # 1. サマリー (KPI) 表示
    st.subheader("📊 サマリー")
    kpi1, kpi2, kpi3, kpi4 = st.columns(4)
    with kpi1:
        st.metric(label="表示データ件数", value=f"{len(filtered_df)} 件")
    with kpi2:
        max_mag = filtered_df["マグニチュード"].max()
        st.metric(label="最大マグニチュード", value=f"M {max_mag:.1f}")
    with kpi3:
        # Get region with most earthquakes
        top_region = filtered_df["震央地名"].mode()[0] if not filtered_df.empty else "-"
        st.metric(label="最多発生地域", value=top_region)
    with kpi4:
        latest_time = filtered_df["発生日時"].max().strftime("%Y-%m-%d %H:%M")
        st.metric(label="最新の地震", value=latest_time)
        
    st.write("---")

    # 2. タブによるレイアウト整理
    tab1, tab2, tab3, tab4 = st.tabs(["📍 マップ", "📈 分析グラフ", "⏱️ 時系列分析", "📋 データ表"])
    
    with tab1:
        st.subheader("震央マップ")
        # Define layer for PyDeck
        filtered_df["radius"] = (10 ** (filtered_df["マグニチュード"] / 2.0)) * 200
        
        layer = pdk.Layer(
            "ScatterplotLayer",
            filtered_df,
            get_position=["経度", "緯度"],
            get_radius="radius",
            get_fill_color=[255, 75, 75, 180],
            pickable=True,
        )
        
        view_state = pdk.ViewState(
            latitude=filtered_df["緯度"].mean(),
            longitude=filtered_df["経度"].mean(),
            zoom=5,
            pitch=0,
        )
        
        st.pydeck_chart(pdk.Deck(
            map_style=None,
            initial_view_state=view_state,
            layers=[layer],
            tooltip={"text": "{震央地名}\nM {マグニチュード} / 最大震度 {最大震度}\n日時: {発生日時}\n深さ: {深さ(km)}km"}
        ))
        
    with tab2:
        col1, col2 = st.columns(2)
        with col1:
            st.subheader("マグニチュード分布")
            fig_mag = px.histogram(filtered_df, x="マグニチュード", nbins=10, 
                                   color_discrete_sequence=['#4B8BBE'])
            st.plotly_chart(fig_mag, use_container_width=True)
            
            st.subheader("地域別発生回数 (上位10地域)")
            region_counts = filtered_df["震央地名"].value_counts().head(10).reset_index()
            region_counts.columns = ["地域", "回数"]
            fig_region = px.bar(region_counts, x="回数", y="地域", orientation='h',
                                color_discrete_sequence=['#FF9900'])
            fig_region.update_layout(yaxis={'categoryorder':'total ascending'})
            st.plotly_chart(fig_region, use_container_width=True)
            
        with col2:
            st.subheader("最大震度分布")
            scale_order = ["1", "2", "3", "4", "5弱", "5強", "6弱", "6強", "7"]
            scale_counts = filtered_df["最大震度"].value_counts().reindex(scale_order).fillna(0).reset_index()
            scale_counts.columns = ["最大震度", "回数"]
            fig_scale = px.bar(scale_counts, x="最大震度", y="回数",
                               color_discrete_sequence=['#FF4B4B'])
            st.plotly_chart(fig_scale, use_container_width=True)
            
            st.subheader("震源の深さ vs マグニチュード")
            fig_depth = px.scatter(filtered_df, x="深さ(km)", y="マグニチュード",
                                   color="マグニチュード", size="マグニチュード",
                                   hover_data=["震央地名", "発生日時"],
                                   color_continuous_scale=px.colors.sequential.YlOrRd)
            st.plotly_chart(fig_depth, use_container_width=True)

    with tab3:
        df_time = filtered_df.sort_values("発生日時")
        
        st.subheader("時系列での地震発生回数")
        # Histogram automatically bins dates/times appropriately
        fig_count = px.histogram(df_time, x="発生日時", nbins=20,
                                 title="期間中の地震発生回数",
                                 color_discrete_sequence=['#FF9900'])
        fig_count.update_layout(yaxis_title="発生回数", bargap=0.1)
        st.plotly_chart(fig_count, use_container_width=True)
        
        st.write("---")
        
        st.subheader("マグニチュードの推移")
        # Time series of magnitude
        fig_time = px.line(df_time, x="発生日時", y="マグニチュード", markers=True,
                           title="発生日時とマグニチュード",
                           hover_data=["震央地名", "最大震度"])
        fig_time.update_traces(line_color="#4B8BBE", marker=dict(size=8, color="#FF4B4B"))
        st.plotly_chart(fig_time, use_container_width=True)
        
    with tab4:
        st.subheader("データ一覧")
        display_cols = ["発生日時", "震央地名", "マグニチュード", "最大震度", "深さ(km)"]
        st.dataframe(
            filtered_df[display_cols].sort_values("発生日時", ascending=False).style.format({
                "発生日時": lambda t: t.strftime("%Y-%m-%d %H:%M:%S")
            }), 
            use_container_width=True
        )

if __name__ == "__main__":
    main()
