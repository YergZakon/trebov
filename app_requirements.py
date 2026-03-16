"""
Интерактивная панель: Регуляторная нагрузка по ОКЭД
====================================================
Позволяет ввести код/название ОКЭД и увидеть:
  - Общее число требований, сфер контроля, органов
  - Разбивку по сферам (sunburst, bar)
  - Разбивку по типам нагрузки
  - Drill-down: при клике на сферу — полный список требований
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from pathlib import Path
import csv
import re

# ─────────────────────────────────────────────────────────
# НАСТРОЙКИ СТРАНИЦЫ
# ─────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Регуляторная нагрузка по ОКЭД",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ─────────────────────────────────────────────────────────
# ЗАГРУЗКА ДАННЫХ (кэшируем)
# ─────────────────────────────────────────────────────────
DATA_DIR = Path(__file__).parent

@st.cache_data(show_spinner="Загрузка данных...")
def load_data():
    # Требования (очищенные: без bad_data и дубликатов)
    req_path = DATA_DIR / "требования" / "data_requirements.csv.gz"
    if req_path.exists():
        req = pd.read_csv(req_path, compression='gzip')
    else:
        req = pd.read_csv(DATA_DIR / "требования" / "требования_очищенные.csv",
                          usecols=['code', 'requirement_ru', 'sphere_ru', 'authority_ru', 'load_type_primary_ru'])

    # Маппинг сфера → ОКЭД
    mapping = pd.read_csv(DATA_DIR / "New Report (8).csv", sep='\t', encoding='utf-16')
    mapping.columns = ['area_activity_id', 'sphere_ru', 'oked_id', 'oked_name_ru']
    mapping['sphere_ru'] = mapping['sphere_ru'].str.strip().str.strip('"').str.strip(';').str.strip()
    mapping['oked_id'] = mapping['oked_id'].astype(str).str.strip()

    # Строим справочник ОКЭД
    oked_catalog = mapping[['oked_id', 'oked_name_ru']].drop_duplicates().sort_values('oked_name_ru')
    oked_catalog['search_label'] = oked_catalog['oked_id'] + ' — ' + oked_catalog['oked_name_ru']

    # Для каждого ОКЭД → список сфер
    oked_to_spheres = mapping.groupby('oked_id')['sphere_ru'].apply(set).to_dict()

    # Требования по сфере
    sphere_req_count = req.groupby('sphere_ru').size().to_dict()

    # Данные о бизнесе по секциям экономики
    biz = pd.read_csv(DATA_DIR / "требования" / "бизнес_по_секциям.csv")

    return req, mapping, oked_catalog, oked_to_spheres, sphere_req_count, biz

req, mapping, oked_catalog, oked_to_spheres, sphere_req_count, biz_sections = load_data()

# Справочник имён ОКЭД
oked_names = dict(zip(mapping['oked_id'], mapping['oked_name_ru']))

# ─────────────────────────────────────────────────────────
# МАППИНГ ОКЭД → СЕКЦИЯ ЭКОНОМИКИ (для данных о бизнесе)
# ─────────────────────────────────────────────────────────
OKED_SECTION_RANGES = [
    (6, 107, 'A'),
    (112, 175, 'B'),
    (180, 923, 'C'),
    (928, 954, 'D'),
    (959, 985, 'E'),
    (990, 1056, 'F'),
    (1061, 1365, 'G'),
    (1370, 1452, 'H'),
    (1456, 1481, 'I'),
    (1503, 1565, 'J'),
    (1570, 1627, 'K'),
    (1632, 1645, 'L'),
    (1650, 1736, 'M'),
    (1741, 1852, 'N'),
    (1875, 1920, 'P'),
    (1924, 1945, 'Q'),
    (1950, 1994, 'R'),
    (1999, 2051, 'S'),
    # ОКЭД 2019+ (новые коды)
    (2069, 2090, 'A'),
    (2091, 2160, 'C'),
    (2161, 2200, 'G'),
    (2201, 2260, 'J'),
    (2261, 2300, 'S'),
]
biz_by_section = dict(zip(biz_sections['section'], biz_sections.to_dict('records')))

def get_section(oked_id):
    """Определить секцию экономики по коду ОКЭД."""
    try:
        code_int = int(oked_id)
    except (ValueError, TypeError):
        return None
    for lo, hi, sec in OKED_SECTION_RANGES:
        if lo <= code_int <= hi:
            return sec
    return None

# Типы нагрузки — цвета
LOAD_TYPE_COLORS = {
    'Операционные процессы': '#2196F3',
    'Инфраструктура и оборудование': '#FF9800',
    'Документы и записи': '#4CAF50',
    'Технические параметры и нормативы': '#9C27B0',
    'Запреты и ограничения': '#F44336',
    'Персонал и обучение': '#00BCD4',
    'Отчетность и уведомления': '#795548',
    'Согласования и разрешения': '#607D8B',
    'Финансовые обязательства': '#E91E63',
}

LOAD_TYPE_ICONS = {
    'Операционные процессы': '⚙️',
    'Инфраструктура и оборудование': '🏗️',
    'Документы и записи': '📄',
    'Технические параметры и нормативы': '📐',
    'Запреты и ограничения': '🚫',
    'Персонал и обучение': '👥',
    'Отчетность и уведомления': '📊',
    'Согласования и разрешения': '✅',
    'Финансовые обязательства': '💰',
}

# ─────────────────────────────────────────────────────────
# CSS
# ─────────────────────────────────────────────────────────
st.markdown("""
<style>
    .big-number { font-size: 2.5rem; font-weight: 700; color: #1a73e8; line-height: 1.1; }
    .big-label { font-size: 0.9rem; color: #666; margin-top: 0.2rem; }
    .sphere-card {
        background: #f8f9fa; border-radius: 8px; padding: 12px 16px;
        border-left: 4px solid #1a73e8; margin-bottom: 8px;
    }
    .sphere-card:hover { background: #e8f0fe; }
    div[data-testid="stMetric"] { background: #f0f6ff; border-radius: 10px; padding: 12px; }
    .stTabs [data-baseweb="tab-list"] { gap: 8px; }
    .stTabs [data-baseweb="tab"] {
        background-color: #f0f0f0; border-radius: 8px 8px 0 0; padding: 8px 20px;
    }
    .stTabs [aria-selected="true"] { background-color: #1a73e8; color: white; }
</style>
""", unsafe_allow_html=True)

# ─────────────────────────────────────────────────────────
# БОКОВАЯ ПАНЕЛЬ — ПОИСК ОКЭД
# ─────────────────────────────────────────────────────────
with st.sidebar:
    st.title("🔍 Поиск по ОКЭД")
    st.markdown("Введите код или часть названия")

    search_query = st.text_input(
        "Код или название ОКЭД",
        placeholder="напр. «нефть» или «добыча»",
        label_visibility="collapsed"
    )

    # Фильтрация — обрезаем русские окончания для лучшего поиска
    def stem_ru(word):
        """Простая обрезка русских окончаний для поиска."""
        word = word.lower().strip()
        # Убираем типичные окончания (ь, и, ы, а, я, ов, ей, ий, ой, ая, ую, ых, ого, ению, ости...)
        for suffix in ['ению', 'ости', 'ного', 'ного', 'тель', 'ных', 'ого', 'ому',
                       'ой', 'ая', 'ую', 'ый', 'ий', 'ов', 'ей', 'ых',
                       'ью', 'ья', 'ие', 'ые', 'ам', 'ом',
                       'и', 'ы', 'а', 'я', 'у', 'о', 'е', 'ь']:
            if len(word) > len(suffix) + 2 and word.endswith(suffix):
                return word[:-len(suffix)]
        return word

    if search_query:
        q = search_query.lower().strip()
        q_stem = stem_ru(q)
        # Ищем и по полному слову, и по корню (минимум 3 символа корня)
        if len(q_stem) >= 3:
            filtered = oked_catalog[
                oked_catalog['search_label'].str.lower().str.contains(q_stem, na=False)
            ]
        else:
            filtered = oked_catalog[
                oked_catalog['search_label'].str.lower().str.contains(q, na=False)
            ]
    else:
        filtered = oked_catalog

    st.caption(f"Найдено: {len(filtered)} видов деятельности")

    # Выбор ОКЭД
    if len(filtered) > 0:
        selected_label = st.selectbox(
            "Выберите вид деятельности",
            options=filtered['search_label'].tolist(),
            index=0,
            label_visibility="collapsed"
        )
        selected_oked = selected_label.split(' — ')[0]
    else:
        st.warning("Ничего не найдено")
        selected_oked = None

    st.divider()

    # Общая статистика
    st.markdown("### 📈 Общая статистика")
    st.metric("Всего требований", f"{len(req):,}")
    st.metric("Сфер контроля", f"{req['sphere_ru'].nunique()}")
    st.metric("Видов ОКЭД", f"{len(oked_catalog)}")
    # Покрытие: доля требований в сферах с ОКЭД-маппингом
    mapped_spheres = set(mapping['sphere_ru'].unique())
    covered = req[req['sphere_ru'].isin(mapped_spheres)]
    st.metric("Покрытие ОКЭД", f"{len(covered)/len(req)*100:.1f}%")

# ─────────────────────────────────────────────────────────
# ОСНОВНОЙ КОНТЕНТ
# ─────────────────────────────────────────────────────────
if selected_oked is None:
    st.title("📊 Регуляторная нагрузка по ОКЭД")
    st.info("Выберите вид деятельности в боковой панели")
    st.stop()

# Данные для выбранного ОКЭД
oked_name = oked_names.get(selected_oked, selected_oked)
spheres = oked_to_spheres.get(selected_oked, set())

# Собираем требования по всем сферам этого ОКЭД
oked_req = req[req['sphere_ru'].isin(spheres)].copy()

# ─────────────────────────────────────────────────────────
# ЗАГОЛОВОК
# ─────────────────────────────────────────────────────────
st.title(f"📊 {oked_name}")
st.caption(f"ОКЭД: {selected_oked}")

# ─────────────────────────────────────────────────────────
# МЕТРИКИ
# ─────────────────────────────────────────────────────────
col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric("Требований", f"{len(oked_req):,}")
with col2:
    st.metric("Сфер контроля", f"{len(spheres)}")
with col3:
    n_organs = oked_req['authority_ru'].nunique()
    st.metric("Контрол. органов", f"{n_organs}")
with col4:
    # Позиция в рейтинге
    all_oked_totals = []
    for oid, sphs in oked_to_spheres.items():
        total = sum(sphere_req_count.get(s, 0) for s in sphs)
        all_oked_totals.append(total)
    all_oked_totals.sort(reverse=True)
    current_total = len(oked_req)
    rank = next((i+1 for i, t in enumerate(all_oked_totals) if t <= current_total), len(all_oked_totals))
    st.metric("Рейтинг нагрузки", f"#{rank} из {len(all_oked_totals)}")

# ─────────────────────────────────────────────────────────
# БЛОК: ДАННЫЕ О БИЗНЕСЕ
# ─────────────────────────────────────────────────────────
section = get_section(selected_oked)
if section and section in biz_by_section:
    biz_info = biz_by_section[section]
    st.divider()
    st.subheader(f"🏢 Субъекты бизнеса: {biz_info['section_name_ru']}")

    bc1, bc2, bc3, bc4, bc5 = st.columns(5)
    with bc1:
        st.metric("Всего субъектов", f"{biz_info['total']:,}")
    with bc2:
        st.metric("Малый бизнес (ЮЛ)", f"{biz_info['small_legal']:,}")
    with bc3:
        st.metric("Средний бизнес (ЮЛ)", f"{biz_info['medium_legal']:,}")
    with bc4:
        st.metric("ИП", f"{biz_info['individual']:,}")
    with bc5:
        farming = biz_info['farming']
        st.metric("КФХ", f"{farming:,}" if farming > 0 else "—")

    # Нагрузка на бизнес: требований на 1 субъект
    if biz_info['total'] > 0:
        ratio = len(oked_req) / biz_info['total']
        st.info(
            f"**{len(oked_req):,}** требований на **{biz_info['total']:,}** субъектов = "
            f"**{ratio:.2f}** требований на 1 субъект бизнеса в секции"
        )

# ─────────────────────────────────────────────────────────
# ТАБЫ
# ─────────────────────────────────────────────────────────
tab1, tab2, tab3, tab4 = st.tabs([
    "📊 По сферам",
    "🏷️ По типам нагрузки",
    "🏛️ По органам",
    "📋 Все требования"
])

# ═══════════════ ТАБ 1: ПО СФЕРАМ ═══════════════
with tab1:
    # Статистика по сферам
    sphere_stats = oked_req.groupby('sphere_ru').agg(
        count=('code', 'size'),
        unique_codes=('code', 'nunique'),
        organs=('authority_ru', 'nunique')
    ).reset_index().sort_values('count', ascending=False)

    col_chart, col_sun = st.columns([3, 2])

    with col_chart:
        # Горизонтальный bar chart
        fig_bar = px.bar(
            sphere_stats.head(20),
            x='count',
            y='sphere_ru',
            orientation='h',
            color='count',
            color_continuous_scale='Blues',
            labels={'count': 'Требований', 'sphere_ru': ''},
            title='Количество требований по сферам контроля'
        )
        fig_bar.update_layout(
            height=max(400, len(sphere_stats.head(20)) * 35),
            yaxis={'categoryorder': 'total ascending'},
            showlegend=False,
            coloraxis_showscale=False,
            margin=dict(l=10, r=10, t=40, b=10)
        )
        # Обрезаем длинные названия по оси Y
        fig_bar.update_yaxes(ticktext=[s[:50] + '...' if len(s) > 50 else s for s in sphere_stats.head(20)['sphere_ru']],
                             tickvals=sphere_stats.head(20)['sphere_ru'].tolist())
        st.plotly_chart(fig_bar, use_container_width=True)

    with col_sun:
        # Sunburst: сфера → тип нагрузки
        sun_data = oked_req.groupby(['sphere_ru', 'load_type_primary_ru']).size().reset_index(name='count')
        sun_data['sphere_short'] = sun_data['sphere_ru'].str[:40]

        fig_sun = px.sunburst(
            sun_data,
            path=['sphere_short', 'load_type_primary_ru'],
            values='count',
            color='load_type_primary_ru',
            color_discrete_map=LOAD_TYPE_COLORS,
            title='Сферы → Типы нагрузки'
        )
        fig_sun.update_layout(height=500, margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig_sun, use_container_width=True)

    # ─── DRILL-DOWN ПО СФЕРАМ ───
    st.divider()
    st.subheader("🔍 Детализация по сфере")

    sphere_options = sphere_stats['sphere_ru'].tolist()
    selected_sphere = st.selectbox(
        "Выберите сферу для просмотра требований",
        options=sphere_options,
        format_func=lambda s: f"{s[:70]}  ({sphere_stats[sphere_stats['sphere_ru']==s]['count'].values[0]} треб.)"
    )

    if selected_sphere:
        sphere_req = oked_req[oked_req['sphere_ru'] == selected_sphere].copy()

        # Мини-статистика сферы
        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            st.metric("Требований в сфере", f"{len(sphere_req):,}")
        with sc2:
            st.metric("Контролирующих органов", f"{sphere_req['authority_ru'].nunique()}")
        with sc3:
            top_load = sphere_req['load_type_primary_ru'].value_counts().index[0] if len(sphere_req) > 0 else '-'
            icon = LOAD_TYPE_ICONS.get(top_load, '')
            st.metric("Основной тип нагрузки", f"{icon} {top_load[:25]}")

        # Типы нагрузки в этой сфере
        load_in_sphere = sphere_req['load_type_primary_ru'].value_counts().reset_index()
        load_in_sphere.columns = ['Тип нагрузки', 'Кол-во']

        fig_load_sphere = px.bar(
            load_in_sphere,
            x='Тип нагрузки',
            y='Кол-во',
            color='Тип нагрузки',
            color_discrete_map=LOAD_TYPE_COLORS,
            title=f'Типы нагрузки: {selected_sphere[:60]}'
        )
        fig_load_sphere.update_layout(
            height=300,
            showlegend=False,
            xaxis_tickangle=-30,
            margin=dict(l=10, r=10, t=40, b=10)
        )
        st.plotly_chart(fig_load_sphere, use_container_width=True)

        # Таблица требований
        st.markdown(f"**Все требования ({len(sphere_req)}):**")

        display_cols = {
            'code': 'Код',
            'requirement_ru': 'Текст требования',
            'authority_ru': 'Контролирующий орган',
            'load_type_primary_ru': 'Тип нагрузки'
        }
        display_df = sphere_req[list(display_cols.keys())].rename(columns=display_cols)

        # Фильтр по типу нагрузки
        load_filter = st.multiselect(
            "Фильтр по типу нагрузки",
            options=sphere_req['load_type_primary_ru'].unique().tolist(),
            default=None
        )
        if load_filter:
            display_df = display_df[display_df['Тип нагрузки'].isin(load_filter)]

        # Поиск по тексту
        text_search = st.text_input("Поиск по тексту требования", placeholder="введите ключевое слово...")
        if text_search:
            display_df = display_df[display_df['Текст требования'].str.lower().str.contains(text_search.lower(), na=False)]

        st.dataframe(
            display_df,
            use_container_width=True,
            height=min(600, max(200, len(display_df) * 35 + 40)),
            column_config={
                'Текст требования': st.column_config.TextColumn(width="large"),
                'Контролирующий орган': st.column_config.TextColumn(width="medium"),
            }
        )

        st.download_button(
            "📥 Скачать CSV",
            data=display_df.to_csv(index=False, encoding='utf-8-sig').encode('utf-8-sig'),
            file_name=f"требования_{selected_oked}_{selected_sphere[:30]}.csv",
            mime="text/csv"
        )

# ═══════════════ ТАБ 2: ПО ТИПАМ НАГРУЗКИ ═══════════════
with tab2:
    load_stats = oked_req['load_type_primary_ru'].value_counts().reset_index()
    load_stats.columns = ['Тип нагрузки', 'Кол-во']
    load_stats['Доля'] = (load_stats['Кол-во'] / load_stats['Кол-во'].sum() * 100).round(1)

    col_pie, col_detail = st.columns([2, 3])

    with col_pie:
        fig_pie = px.pie(
            load_stats,
            names='Тип нагрузки',
            values='Кол-во',
            color='Тип нагрузки',
            color_discrete_map=LOAD_TYPE_COLORS,
            title='Структура регуляторной нагрузки',
            hole=0.4
        )
        fig_pie.update_layout(height=450, margin=dict(l=10, r=10, t=40, b=10))
        fig_pie.update_traces(textinfo='percent+label', textposition='outside')
        st.plotly_chart(fig_pie, use_container_width=True)

    with col_detail:
        # Таблица типов нагрузки с иконками
        for _, row in load_stats.iterrows():
            lt = row['Тип нагрузки']
            icon = LOAD_TYPE_ICONS.get(lt, '')
            cnt = row['Кол-во']
            pct = row['Доля']
            color = LOAD_TYPE_COLORS.get(lt, '#999')

            st.markdown(f"""
            <div style="display:flex; align-items:center; margin-bottom:8px; padding:10px;
                        background:linear-gradient(90deg, {color}15 0%, {color}05 100%);
                        border-left:4px solid {color}; border-radius:6px;">
                <span style="font-size:1.5rem; margin-right:12px;">{icon}</span>
                <div style="flex:1;">
                    <div style="font-weight:600;">{lt}</div>
                    <div style="color:#666; font-size:0.85rem;">{cnt:,} требований</div>
                </div>
                <div style="font-size:1.3rem; font-weight:700; color:{color};">{pct}%</div>
            </div>
            """, unsafe_allow_html=True)

    # Heatmap: сфера × тип нагрузки
    st.divider()
    st.subheader("🗺️ Тепловая карта: Сфера × Тип нагрузки")

    heatmap_data = oked_req.groupby(['sphere_ru', 'load_type_primary_ru']).size().unstack(fill_value=0)
    # Сокращаем названия
    heatmap_data.index = [s[:45] + '...' if len(s) > 45 else s for s in heatmap_data.index]

    fig_heat = px.imshow(
        heatmap_data.values,
        x=heatmap_data.columns.tolist(),
        y=heatmap_data.index.tolist(),
        color_continuous_scale='YlOrRd',
        labels={'color': 'Требований'},
        aspect='auto'
    )
    fig_heat.update_layout(
        height=max(400, len(heatmap_data) * 28),
        xaxis_tickangle=-30,
        margin=dict(l=10, r=10, t=10, b=10)
    )
    st.plotly_chart(fig_heat, use_container_width=True)

# ═══════════════ ТАБ 3: ПО ОРГАНАМ ═══════════════
with tab3:
    organ_stats = oked_req.groupby('authority_ru').agg(
        count=('code', 'size'),
        spheres=('sphere_ru', 'nunique'),
        load_types=('load_type_primary_ru', 'nunique')
    ).reset_index().sort_values('count', ascending=False)

    # Горизонтальный bar chart
    fig_organ = px.bar(
        organ_stats.head(15),
        x='count',
        y='authority_ru',
        orientation='h',
        color='spheres',
        color_continuous_scale='Viridis',
        labels={'count': 'Требований', 'authority_ru': '', 'spheres': 'Сфер'},
        title='Контролирующие органы (ТОП-15)'
    )
    fig_organ.update_layout(
        height=max(400, len(organ_stats.head(15)) * 40),
        yaxis={'categoryorder': 'total ascending'},
        margin=dict(l=10, r=10, t=40, b=10)
    )
    fig_organ.update_yaxes(
        ticktext=[s[:55] + '...' if len(s) > 55 else s for s in organ_stats.head(15)['authority_ru']],
        tickvals=organ_stats.head(15)['authority_ru'].tolist()
    )
    st.plotly_chart(fig_organ, use_container_width=True)

    # Таблица
    st.dataframe(
        organ_stats.rename(columns={
            'authority_ru': 'Орган',
            'count': 'Требований',
            'spheres': 'Сфер контроля',
            'load_types': 'Типов нагрузки'
        }),
        use_container_width=True,
        height=400,
        column_config={
            'Орган': st.column_config.TextColumn(width="large"),
        }
    )

# ═══════════════ ТАБ 4: ВСЕ ТРЕБОВАНИЯ ═══════════════
with tab4:
    st.subheader(f"Все требования для ОКЭД {selected_oked} ({len(oked_req):,})")

    # Фильтры
    fc1, fc2, fc3 = st.columns(3)
    with fc1:
        f_sphere = st.multiselect("Сфера", options=sorted(oked_req['sphere_ru'].unique()), key='tab4_sphere')
    with fc2:
        f_load = st.multiselect("Тип нагрузки", options=sorted(oked_req['load_type_primary_ru'].unique()), key='tab4_load')
    with fc3:
        f_text = st.text_input("Поиск по тексту", key='tab4_text', placeholder="ключевое слово...")

    filtered_req = oked_req.copy()
    if f_sphere:
        filtered_req = filtered_req[filtered_req['sphere_ru'].isin(f_sphere)]
    if f_load:
        filtered_req = filtered_req[filtered_req['load_type_primary_ru'].isin(f_load)]
    if f_text:
        filtered_req = filtered_req[filtered_req['requirement_ru'].str.lower().str.contains(f_text.lower(), na=False)]

    st.caption(f"Показано: {len(filtered_req):,} требований")

    all_display = filtered_req[['code', 'requirement_ru', 'sphere_ru', 'authority_ru', 'load_type_primary_ru']].rename(columns={
        'code': 'Код',
        'requirement_ru': 'Текст требования',
        'sphere_ru': 'Сфера',
        'authority_ru': 'Орган',
        'load_type_primary_ru': 'Тип нагрузки'
    })

    st.dataframe(
        all_display,
        use_container_width=True,
        height=600,
        column_config={
            'Текст требования': st.column_config.TextColumn(width="large"),
            'Сфера': st.column_config.TextColumn(width="medium"),
        }
    )

    st.download_button(
        "📥 Скачать полный CSV",
        data=all_display.to_csv(index=False, encoding='utf-8-sig').encode('utf-8-sig'),
        file_name=f"все_требования_ОКЭД_{selected_oked}.csv",
        mime="text/csv",
        key="download_all"
    )
