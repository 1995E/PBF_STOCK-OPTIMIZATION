import os, re
import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

st.set_page_config(page_title='SAP Materials Analytics', layout='wide')
st.title('SAP Maintenance, Materials & Procurement Analytics')
try:
    url = st.secrets.get('DATABASE_URL', os.getenv('DATABASE_URL'))
except Exception:
    url = os.getenv('DATABASE_URL')
if not url:
    st.error('Set DATABASE_URL in Streamlit secrets.'); st.stop()
engine = create_engine(url, pool_pre_ping=True)
def query(sql):
    with engine.connect() as c:
        return pd.read_sql_query(text(sql), c)
def q(s): return '"'+str(s).replace('"','""')+'"'
def norm(s): return re.sub('[^a-z0-9]', '', str(s).lower())
try:
    schema = query("SELECT table_name,column_name,data_type FROM information_schema.columns WHERE table_schema='public' ORDER BY table_name,ordinal_position")
except Exception as e:
    st.error(str(e)); st.stop()
tables = sorted(schema.table_name.unique())
aliases = {
 'wo': {'id':['workOrder','orderNumber','order'], 'material':['materialNumber','material'], 'plant':['plant','plantCode'], 'qty':['requiredQuantity','quantity'], 'pr':['purchaseRequisition','requisitionNumber'], 'item':['purchaseRequisitionItem','requisitionItem']},
 'pr': {'id':['purchaseRequisition','requisitionNumber'], 'item':['purchaseRequisitionItem','requisitionItem'], 'wo':['workOrder','orderNumber'], 'material':['materialNumber','material'], 'plant':['plant','plantCode'], 'qty':['quantity','requestedQuantity']},
 'po': {'id':['purchaseOrder','purchaseOrderNumber'], 'item':['purchaseOrderItem','itemNumber'], 'pr':['purchaseRequisition','requisitionNumber'], 'pr_item':['purchaseRequisitionItem','requisitionItem'], 'material':['materialNumber','material'], 'plant':['plant','plantCode'], 'qty':['orderQuantity','quantity'], 'received':['receivedQuantity','goodsReceiptQuantity']},
 'stock': {'material':['Material','materialNumber'], 'plant':['Plant code','plantCode','plant'], 'qty':['Stock Quantity','stockQuantity'], 'blocked':['Blocked Stock Qty','blockedStock'], 'value':['Stock Value','stockValue'], 'fasd':['FASD'], 'valuation':['Valuation Type','valuationType']},
 'planned': {'material':['materialNumber','material'], 'plant':['plant','plantCode'], 'qty':['quantity','plannedQuantity']}
}
hints={'wo':'tracking_wo','pr':'tracking_pr','po':'tracking_po','stock':'complete_material','planned':'planned_orders'}
mapdata={}
st.sidebar.header('Database relationship mapping')
for role, fields in aliases.items():
    found=next((t for t in tables if hints[role] in t.lower()), None)
    choices=['(none)']+tables
    tab=st.sidebar.selectbox(role.upper()+' source',choices,index=choices.index(found) if found else 0)
    cols=schema.loc[schema.table_name==tab,'column_name'].tolist()
    mapping={}
    with st.sidebar.expander(role.upper()+' column mapping'):
        for field, names in fields.items():
            guess=next((c for n in names for c in cols if norm(c)==norm(n)),None)
            opts=['(none)']+cols
            selected=st.selectbox(field,opts,index=opts.index(guess) if guess else 0,key=role+field)
            mapping[field]=None if selected=='(none)' else selected
    mapdata[role]=(None if tab=='(none)' else tab,mapping)
def expr(role,field,kind='text'):
    name=mapdata[role][1].get(field)
    if not name: return 'NULL::numeric' if kind=='numeric' else 'NULL::text'
    e='s.'+q(name)
    if kind=='text': return 'NULLIF(BTRIM('+e+'::text),\'\')'
    clean="regexp_replace("+e+"::text, '[^0-9.\\-]', '', 'g')"
    return "CASE WHEN "+clean+" ~ '^[-]?[0-9]+(\\.[0-9]+)?$' THEN "+clean+"::numeric ELSE NULL END"
def definitions():
    sql=[]
    for role, (tab, fields) in mapdata.items():
        if not tab: continue
        parts=[expr(role,f,'numeric' if f in ('qty','blocked','value','received') else 'text')+' AS '+q(f) for f in fields]
        sql.append('CREATE OR REPLACE VIEW public.'+q('analytics_src_'+role)+' AS SELECT '+','.join(parts)+' FROM public.'+q(tab)+' s')
    if mapdata['stock'][0]:
        sql.append('CREATE OR REPLACE VIEW public.analytics_stock AS SELECT material,plant,fasd,valuation,SUM(COALESCE(qty,0)) stock_qty,SUM(COALESCE(blocked,0)) blocked_qty,SUM(COALESCE(value,0)) stock_value FROM public.analytics_src_stock WHERE material IS NOT NULL AND plant IS NOT NULL GROUP BY material,plant,fasd,valuation')
        sql.append('CREATE OR REPLACE VIEW public.analytics_stock_totals AS SELECT material,plant,SUM(stock_qty) stock_qty,SUM(blocked_qty) blocked_qty,SUM(stock_value) stock_value FROM public.analytics_stock GROUP BY material,plant')
    if mapdata['wo'][0]:
        sql.append('CREATE OR REPLACE VIEW public.analytics_wo AS SELECT id work_order,material,plant,pr,item,SUM(COALESCE(qty,0)) required_qty FROM public.analytics_src_wo WHERE material IS NOT NULL AND plant IS NOT NULL GROUP BY id,material,plant,pr,item')
        sql.append('CREATE OR REPLACE VIEW public.analytics_demand AS SELECT material,plant,SUM(required_qty) required_qty,COUNT(DISTINCT work_order) work_orders FROM public.analytics_wo GROUP BY material,plant')
    if mapdata['wo'][0] and mapdata['stock'][0]:
        sql.append("CREATE OR REPLACE VIEW public.analytics_availability AS SELECT d.*,COALESCE(s.stock_qty,0) stock_qty,COALESCE(s.stock_value,0) stock_value,GREATEST(d.required_qty-COALESCE(s.stock_qty,0),0) shortage_qty,CASE WHEN s.material IS NULL THEN 'No stock record' WHEN COALESCE(s.stock_qty,0)=0 THEN 'No stock' WHEN d.required_qty>COALESCE(s.stock_qty,0) THEN 'Shortage' ELSE 'Available' END availability_status FROM public.analytics_demand d LEFT JOIN public.analytics_stock_totals s ON d.material=s.material AND d.plant=s.plant")
    if mapdata['wo'][0] and mapdata['pr'][0]:
        sql.append("CREATE OR REPLACE VIEW public.analytics_wo_pr AS SELECT w.*,r.id requisition,r.item requisition_item,r.qty pr_qty,CASE WHEN r.id IS NULL THEN 'Not linked' ELSE 'Direct reference' END link_status FROM public.analytics_wo w LEFT JOIN public.analytics_src_pr r ON w.pr=r.id AND w.item=r.item WHERE w.pr IS NOT NULL")
    if mapdata['pr'][0] and mapdata['po'][0]:
        sql.append("CREATE OR REPLACE VIEW public.analytics_pr_po AS SELECT r.id requisition,r.item requisition_item,r.wo work_order,r.material,r.plant,r.qty pr_qty,p.id purchase_order,p.item po_item,p.qty po_qty,p.received received_qty,CASE WHEN p.received IS NULL OR p.qty IS NULL THEN NULL ELSE GREATEST(p.qty-p.received,0) END outstanding_qty FROM public.analytics_src_pr r LEFT JOIN public.analytics_src_po p ON r.id=p.pr AND r.item=p.pr_item")
    if mapdata['wo'][0] and mapdata['stock'][0]:
        sql.append('CREATE OR REPLACE VIEW public.analytics_executive AS SELECT * FROM public.analytics_availability')
    if mapdata['planned'][0]:
        sql.append('CREATE OR REPLACE VIEW public.analytics_planned AS SELECT material,plant,SUM(COALESCE(qty,0)) planned_qty FROM public.analytics_src_planned GROUP BY material,plant')
    return sql
names=['analytics_planned','analytics_executive','analytics_pr_po','analytics_wo_pr','analytics_availability','analytics_demand','analytics_wo','analytics_stock_totals','analytics_stock']+['analytics_src_'+x for x in aliases]
tabs=st.tabs(['Setup','Executive','Work Orders','Availability','WO to PR','PR to PO','Inventory','Valuation','Planned Orders'])
with tabs[0]:
    st.subheader('Source tables and columns')
    st.dataframe(schema,use_container_width=True)
    sql=definitions()
    with st.expander('Review generated SQL'):
        st.code(';\n'.join(sql)+';',language='sql')
    st.warning('Check all mappings before deployment. Stock Quantity must represent usable stock, not blocked or duplicated valuation rows. Direct joins require document item numbers.')
    if st.button('Deploy analytical views',type='primary'):
        try:
            with engine.begin() as conn:
                for name in names: conn.execute(text('DROP VIEW IF EXISTS public.'+q(name)))
                for stmt in sql: conn.execute(text(stmt))
            st.success('Views deployed in one transaction.')
        except Exception as e: st.error('Transaction rolled back: '+str(e))
viewnames=['analytics_executive','analytics_wo','analytics_availability','analytics_wo_pr','analytics_pr_po','analytics_stock','analytics_stock_totals','analytics_planned']
for tab,name in zip(tabs[1:],viewnames):
    with tab:
        st.subheader(name.replace('analytics_','').replace('_',' ').title())
        try:
            df=query('SELECT * FROM public.'+q(name)+' LIMIT 20000')
            if 'plant' in df:
                selected=st.multiselect('Plant',sorted(df.plant.dropna().unique().tolist()),key=name)
                if selected: df=df[df.plant.isin(selected)]
            if name=='analytics_executive' and not df.empty:
                a,b,c=st.columns(3)
                a.metric('Demand',f'{df.required_qty.sum():,.0f}')
                b.metric('Shortage',f'{df.shortage_qty.sum():,.0f}')
                c.metric('Stock value (source currency)',f'{df.stock_value.sum():,.2f}')
                st.bar_chart(df.groupby('availability_status').size())
            st.dataframe(df,use_container_width=True,hide_index=True)
            st.download_button('Download displayed CSV',df.to_csv(index=False).encode(),name+'.csv','text/csv',key=name)
            if len(df)==20000: st.info('First 20,000 rows only. Totals may be incomplete.')
        except Exception as e: st.info('Deploy views in Setup or check mappings. '+str(e)[:180])
