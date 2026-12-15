import os, re, json, sqlite3, uuid
from datetime import datetime, timedelta
from pathlib import Path
import streamlit as st
import pandas as pd

APP_DIR = Path(__file__).parent
DB_PATH = APP_DIR / 'bharattrip_demo.db'
STATUSES = ['New – AI Captured','Verification Required','Pending Information','Ready for Finance','Submitted to Finance','Finance Review','Pending Supplier','Pending Approval','Pending Information – Finance','Refund Approved','Approved – Awaiting Payout','Refund Processed','Rejected','Closed','Reopened – Reconsideration']
CHANNELS = ['Email','WhatsApp','Phone','Portal']
TEMPLATES = {
 'Information required': 'Hello {agent}, we have received your refund request for booking {booking}. To proceed, please share: {missing}. Your reference is {ticket}.',
 'Request received': 'Hello {agent}, we have received your refund request for booking {booking}. Your reference is {ticket}. We will share updates as the request progresses.',
 'Submitted to Finance': 'Hello {agent}, your refund request {ticket} for booking {booking} has been submitted to our Finance team for review.',
 'Refund processed': 'Hello {agent}, the refund for booking {booking} has been processed. Reference: {ticket}. Please allow your bank/payment provider time to reflect the credit.',
 'Additional review': 'Hello {agent}, we are reviewing the additional information for booking {booking}. Your reference is {ticket}. We will update you when the review is complete.'
}

def conn():
    c=sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory=sqlite3.Row
    return c

def init_db():
    with conn() as c:
        c.execute('''CREATE TABLE IF NOT EXISTS tickets (
          master_id TEXT PRIMARY KEY, created_at TEXT, original_request_at TEXT, channel TEXT,
          agent_id TEXT, agent_name TEXT, agent_email TEXT, booking_id TEXT, passenger TEXT,
          segment TEXT, route TEXT, booking_amount REAL, refund_type TEXT, refund_reason TEXT,
          requested_amount REAL, currency TEXT, status TEXT, support_owner TEXT, finance_owner TEXT,
          pending_reason TEXT, next_action TEXT, followup_date TEXT, finance_submitted_at TEXT, finance_ack_at TEXT,
          supplier_status TEXT, approved_amount REAL, deduction_amount REAL, deduction_reason TEXT,
          payout_status TEXT, actual_paid REAL, payout_reference TEXT, extraction_method TEXT,
          confidence REAL, source_text TEXT, updated_at TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS interactions (
          interaction_id TEXT PRIMARY KEY, master_id TEXT, created_at TEXT, channel TEXT,
          direction TEXT, summary TEXT, source_text TEXT, FOREIGN KEY(master_id) REFERENCES tickets(master_id))''')
        c.execute('''CREATE TABLE IF NOT EXISTS audit (
          audit_id TEXT PRIMARY KEY, master_id TEXT, created_at TEXT, actor TEXT, action TEXT, details TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS notifications (
          notification_id TEXT PRIMARY KEY, master_id TEXT, created_at TEXT, recipient TEXT,
          template TEXT, body TEXT, delivery_status TEXT, sent_by TEXT)''')
        columns={row['name'] for row in c.execute('PRAGMA table_info(tickets)').fetchall()}
        if 'agency_name' not in columns:
            c.execute('ALTER TABLE tickets ADD COLUMN agency_name TEXT')
        if 'finance_submitted_at' not in columns:
            c.execute('ALTER TABLE tickets ADD COLUMN finance_submitted_at TEXT')
        n=c.execute('SELECT COUNT(*) n FROM tickets').fetchone()['n']
        if n==0: seed(c)

def seed(c):
    now=datetime.now()
    rows=[
      ('MRT-10001','TA-204','Aarav Mehta','ops@peakjourneys.example','BK-DEL-8201','Riya Sharma','DEL-DXB',42500,'Full','Flight cancellation',42500,'Pending Information','Support – Priya','Finance – Rahul','Passenger name confirmation required','Contact agent for passenger confirmation',None,'Not started',None,None,'Not initiated',None,None,'Rule-based',0.94,'Demo seed record'),
      ('MRT-10002','TA-118','Neha Iyer','refunds@nomadtravel.example','BK-BLR-4102','Kabir Rao','BLR-MAA',18200,'Partial','Schedule change',9000,'Finance Review','Support – Priya','Finance – Rahul',None,'Finance to validate supplier refund',None,'Awaiting supplier',None,None,'Not initiated',None,None,'Rule-based',0.91,'Demo seed record'),
      ('MRT-10003','TA-204','Aarav Mehta','ops@peakjourneys.example','BK-MUM-3309','Anaya Shah','BOM-GOI',26500,'Full','Passenger cancellation',26500,'Approved – Awaiting Payout','Support – Dev','Finance – Meera',None,'Finance to initiate payout',None,'Confirmed',25000,1500,'Processing',None,None,'Rule-based',0.97,'Demo seed record'),
      ('MRT-10004','TA-309','Ishita Das','care@skyroute.example','BK-HYD-7710','Arjun Nair','HYD-DEL',14700,'Full','Flight cancellation',14700,'Refund Processed','Support – Dev','Finance – Meera',None,'Communicate outcome to agent',None,'Confirmed',14700,0,'Processed','14700','BTX-938120','Rule-based',0.99,'Demo seed record')]
    for i,r in enumerate(rows):
        (mid,aid,an,ae,bid,pax,route,bamt,rt,reason,req,status,so,fo,pr,na,fu,sup,approved,ded,ps,paid,pref,method,conf,src)=r
        created=(now-timedelta(days=2+i*3)).isoformat(timespec='seconds')
        c.execute('''INSERT INTO tickets (master_id,created_at,original_request_at,channel,agent_id,agent_name,agent_email,booking_id,passenger,segment,route,booking_amount,refund_type,refund_reason,requested_amount,currency,status,support_owner,finance_owner,pending_reason,next_action,followup_date,finance_ack_at,supplier_status,approved_amount,deduction_amount,deduction_reason,payout_status,actual_paid,payout_reference,extraction_method,confidence,source_text,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
          (mid,created,created,'Email' if i%2==0 else 'WhatsApp',aid,an,ae,bid,pax,'SEG-1',route,bamt,rt,reason,req,'INR',status,so,fo,pr,na,fu,None,sup,approved,ded,None,ps,float(paid) if paid else None,pref,method,conf,src,created))
        c.execute('INSERT INTO interactions VALUES (?,?,?,?,?,?,?)',(str(uuid.uuid4()),mid,created,'Email','Inbound','Initial refund request',src))

def log(c, mid, actor, action, details):
    c.execute('INSERT INTO audit VALUES (?,?,?,?,?,?)',(str(uuid.uuid4()),mid,datetime.now().isoformat(timespec='seconds'),actor,action,details))

def local_extract(text, channel):
    """Conservative rule-based extraction. Never invent missing values."""
    def grab(pattern):
        m=re.search(pattern,text,re.I|re.M)
        return m.group(1).strip(' \t\r\n.,:;') if m else None

    booking=grab(r'\b(?:booking\s*(?:id|ref(?:erence)?)?|pnr)\s*(?:is\s+|[:#=-]\s*)?([A-Z0-9][A-Z0-9-]{3,})')
    agent_id=grab(r'\b(?:travel\s*agent\s*id|agent\s*id)\s*(?:is\s+|[:#=-]\s*)?([A-Z]{1,6}-[A-Z0-9-]+|[A-Z0-9]{3,})\b')
    email=grab(r'\b([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})\b')

    agent_name=grab(r'\b(?:agent\s*name|contact\s*name|represented\s+by)\s*(?:is\s+|[:=-]\s*)?([A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,3})(?=[,.;\n]|$)')
    if not agent_name:
        agent_name=grab(r'\b(?:Regards|Thanks|Thank you),?\s*\n\s*([A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,3})(?=[,.;\n]|$)')
    agency_name=grab(r"\b(?:travel\s*agency|agency|company)\s*(?:is\s+|[:=-]\s*)?([A-Z][A-Za-z0-9&'.-]*(?:\s+[A-Z][A-Za-z0-9&'.-]*){0,5})(?=[,.;\n]|$)")
    if not agency_name:
        agency_name=grab(r"\b(?:from|we are)\s+([A-Z][A-Za-z0-9&'.-]*(?:\s+[A-Z][A-Za-z0-9&'.-]*){0,5})\s+(?:travel agency|travel agents?)\b")

    amount=grab(r'\b(?:requested\s+refund\s+amount|refund\s+amount|refund)\s*(?:is\s+|[:=]\s*)?(?:INR|Rs\.?|₹)?\s*([0-9][0-9,]*(?:\.\d{1,2})?)')
    booking_amount=grab(r'\b(?:total\s+booking\s+amount|booking\s+amount)\s*(?:is\s+|[:=]\s*)?(?:INR|Rs\.?|₹)?\s*([0-9][0-9,]*(?:\.\d{1,2})?)')

    # Prefer an explicit city route. Do not mistake a code embedded in the
    # Booking ID (for example BK-PUN-GOI-5501) for an airport-pair route.
    route=None
    city=re.search(r"\bfrom\s+([A-Z][A-Za-z .'-]{1,35}?)\s+to\s+([A-Z][A-Za-z .'-]{1,35}?)(?=[.,;\n]|$)",text,re.I)
    if city:
        route=f'{city.group(1).strip()} to {city.group(2).strip()}'
    else:
        labelled_city=re.search(r"\b(?:route|sector)\s*(?:is\s+|[:=#-]\s*)?([A-Z][A-Za-z .'-]{1,35}?)\s+to\s+([A-Z][A-Za-z .'-]{1,35}?)(?=[.,;\n]|$)",text,re.I)
        labelled_airport=re.search(r'\b(?:route|sector)\s*(?:is\s+|[:=#-]\s*)?([A-Z]{3})\s*[-–]\s*([A-Z]{3})\b',text,re.I)
        standalone_airport=re.search(r'(?<![A-Z0-9-])([A-Z]{3})\s*[-–]\s*([A-Z]{3})(?![A-Z0-9-])',text,re.I)
        if labelled_city:
            route=f'{labelled_city.group(1).strip()} to {labelled_city.group(2).strip()}'
        elif labelled_airport:
            route=f'{labelled_airport.group(1).upper()}-{labelled_airport.group(2).upper()}'
        elif standalone_airport:
            route=f'{standalone_airport.group(1).upper()}-{standalone_airport.group(2).upper()}'

    passenger=grab(r'\b(?:passenger|traveller|traveler)\s*(?:full\s*)?(?:name|reference)\s*(?:is\s+|[:=]\s*)([A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,3})(?=[,.;\n]|$)')
    segment=grab(r'\b(?:flight\s*)?segment(?:\s*id)?\s*(?:is\s+|[:=]\s*)([A-Z0-9][A-Z0-9-]{1,})')
    reason=None
    if re.search(r'\b(cancel|cancelled|cancellation)\b',text,re.I):
        reason='Flight cancellation'
    elif re.search(r'\b(schedule change|reschedule|time change)\b',text,re.I):
        reason='Schedule change'
    explicit_partial=re.search(r'\bpartial\s+refund\b|\brefund\s+type\s*(?:is|[:=])\s*partial\b',text,re.I)
    explicit_full=re.search(r'\bfull\s+refund\b|\brefund\s+type\s*(?:is|[:=])\s*full\b',text,re.I)
    refund_type='Partial' if explicit_partial else ('Full' if explicit_full else 'Not Specified')

    missing=[]
    if not booking: missing.append('Booking ID')
    if not agent_id: missing.append('Travel Agent ID')
    if not email: missing.append('Travel agent email')
    if not passenger: missing.append('Passenger name/reference')
    if not route: missing.append('Flight route/segment')

    extracted=sum(bool(x) for x in [booking,agent_id,agent_name,agency_name,email,passenger,route,amount,booking_amount])
    confidence=round(0.45+0.055*extracted,2)
    provenance={
        'booking_id':'Extracted' if booking else 'Not provided',
        'agent_id':'Extracted' if agent_id else 'Not provided',
        'agent_name':'Extracted' if agent_name else 'Not provided',
        'agency_name':'Extracted' if agency_name else 'Not provided',
        'agent_email':'Extracted' if email else 'Not provided',
        'passenger':'Extracted' if passenger else 'Not provided',
        'segment':'Extracted' if segment else 'Not provided',
        'route':'Extracted' if route else 'Not provided',
        'booking_amount':'Extracted' if booking_amount else 'Not provided',
        'requested_amount':'Extracted' if amount else 'Not provided',
        'refund_reason':'Inferred from message' if reason else 'Not specified',
        'refund_type':'Explicitly stated' if refund_type!='Not Specified' else 'Not specified'
    }
    return {'booking_id':booking,'agent_id':agent_id,'agent_name':agent_name,'agency_name':agency_name,
            'agent_email':email,'passenger':passenger,'segment':segment,'route':route,
            'requested_amount':float(amount.replace(',','')) if amount else None,
            'booking_amount':float(booking_amount.replace(',','')) if booking_amount else None,
            'refund_reason':reason or 'Not specified','refund_type':refund_type,
            'missing':missing,'provenance':provenance,'confidence':confidence,
            'method':'Local rule-based extraction'}

def ai_extract(text, channel):
    key=os.getenv('OPENAI_API_KEY')
    if not key: return local_extract(text,channel)
    try:
        from openai import OpenAI
        client=OpenAI(api_key=key)
        prompt='Extract a travel refund request into JSON only. Never invent missing values. Return keys: booking_id, agent_id, agent_name, agency_name, agent_email, passenger, segment, route, requested_amount, booking_amount, refund_reason, refund_type. Use null for unknown; refund_type must be Full, Partial, or Not Specified. route may be city names or airport codes. refund_reason may be inferred only from clear message context. Text:\n'+text
        resp=client.responses.create(model=os.getenv('OPENAI_MODEL','gpt-4.1-mini'),input=prompt)
        raw=resp.output_text
        data=json.loads(re.search(r'\{.*\}',raw,re.S).group(0))
        keys=['booking_id','agent_id','agent_name','agency_name','agent_email','passenger','segment','route','requested_amount','booking_amount','refund_reason','refund_type']
        data={k:data.get(k) for k in keys}
        rule_based_route=local_extract(text,channel).get('route')
        if rule_based_route:
            data['route']=rule_based_route
        explicit_partial=re.search(r'\bpartial\s+refund\b|\brefund\s+type\s*(?:is|[:=])\s*partial\b',text,re.I)
        explicit_full=re.search(r'\bfull\s+refund\b|\brefund\s+type\s*(?:is|[:=])\s*full\b',text,re.I)
        data['refund_type']='Partial' if explicit_partial else ('Full' if explicit_full else 'Not Specified')
        required=['booking_id','agent_id','agent_email','passenger','route']
        missing=[x.replace('_',' ').title() for x in required if not data.get(x)]
        data['provenance']={k:('Extracted' if data.get(k) else 'Not provided') for k in keys}
        if data.get('refund_reason'): data['provenance']['refund_reason']='Inferred from message'
        if data.get('refund_type') in ['Full','Partial']: data['provenance']['refund_type']='Explicitly stated'
        data.update({'missing':missing,'confidence':0.85 if len(missing)<=1 else 0.65,'method':'LLM-assisted extraction (review required)'})
        return data
    except Exception as e:
        d=local_extract(text,channel); d['method']='Local fallback (LLM unavailable)'; d['llm_note']=str(e)[:180]; return d

def all_tickets():
    with conn() as c: return pd.read_sql_query('SELECT * FROM tickets ORDER BY created_at DESC',c)

def money(v): return '—' if pd.isna(v) or v is None else f'₹{float(v):,.2f}'

def display_value(v, fallback='Not provided'):
    return fallback if v is None or pd.isna(v) or not str(v).strip() or str(v).strip().lower() in {'nan','none'} else str(v)

def is_blank_value(v):
    return v is None or pd.isna(v) or not str(v).strip() or str(v).strip().lower() in {'nan','none'}

def backfill_verified_followup_fields():
    """Idempotently fill blank non-Finance fields from already verified linked interactions."""
    with conn() as c:
        linked=c.execute("""
            SELECT i.interaction_id,i.master_id,i.channel,i.source_text
            FROM interactions i
            WHERE EXISTS (
                SELECT 1 FROM audit a
                WHERE a.master_id=i.master_id
                  AND a.action='Follow-up interaction linked'
                  AND a.details LIKE '%' || i.interaction_id || '%'
            )
            ORDER BY i.created_at
        """).fetchall()
        for interaction in linked:
            if not interaction['source_text']:
                continue
            extracted=local_extract(interaction['source_text'],interaction['channel'])
            candidates={
                'agent_name':extracted.get('agent_name'),
                'agency_name':extracted.get('agency_name'),
                'agent_email':extracted.get('agent_email'),
                'passenger':extracted.get('passenger'),
                'segment':extracted.get('segment'),
                'route':extracted.get('route'),
                'refund_type':extracted.get('refund_type'),
                'refund_reason':extracted.get('refund_reason'),
                'booking_amount':extracted.get('booking_amount'),
                'requested_amount':extracted.get('requested_amount')
            }
            master=c.execute('SELECT * FROM tickets WHERE master_id=?',(interaction['master_id'],)).fetchone()
            if master is None:
                continue
            updates=[]
            values=[]
            filled=[]
            for field_name,new_value in candidates.items():
                if new_value is None or not str(new_value).strip() or str(new_value).strip().casefold() in {'not specified','not provided','none','nan'}:
                    continue
                if is_blank_value(master[field_name]):
                    updates.append(f'{field_name}=?')
                    values.append(new_value)
                    filled.append(field_name)
            if updates:
                values.extend([datetime.now().isoformat(timespec='seconds'),interaction['master_id']])
                c.execute(f"UPDATE tickets SET {', '.join(updates)},updated_at=? WHERE master_id=?",values)
                log(c,interaction['master_id'],'System','Master ticket backfilled from verified follow-up',
                    f'Interaction ID={interaction["interaction_id"]}; blank fields populated: '+', '.join(filled))

def correct_routes_copied_from_booking_ids():
    """Correct legacy route values that were accidentally matched inside Booking IDs."""
    with conn() as c:
        rows=c.execute('SELECT master_id,booking_id,route,source_text FROM tickets').fetchall()
        for row in rows:
            if is_blank_value(row['booking_id']) or is_blank_value(row['route']) or not row['source_text']:
                continue
            old_route=str(row['route']).strip()
            if old_route.upper() not in str(row['booking_id']).upper():
                continue
            corrected=local_extract(row['source_text'],'').get('route')
            if corrected and corrected.casefold()!=old_route.casefold():
                now=datetime.now().isoformat(timespec='seconds')
                c.execute('UPDATE tickets SET route=?,updated_at=? WHERE master_id=?',(corrected,now,row['master_id']))
                log(c,row['master_id'],'System','Route corrected from original request text',
                    f'Previous route={old_route}; corrected route={corrected}; booking ID retained={row["booking_id"]}')

st.set_page_config(page_title='BharatTrip Refund Operations PoC',page_icon='✈️',layout='wide')
init_db()
backfill_verified_followup_fields()
correct_routes_copied_from_booking_ids()
st.title('✈️ BharatTrip | AI Refund Operations PoC')
st.caption('Functional proof of concept • Synthetic demo data • Notifications are simulated')
with st.sidebar:
    st.header('Demo workspace')
    role=st.selectbox('Sign in as role',['Support','Finance','Manager'])
    user=st.selectbox('Demo user', {'Support':['Support – Priya','Support – Dev'],'Finance':['Finance – Rahul','Finance – Meera'],'Manager':['Operations Manager']}[role])
    st.divider()
    st.caption('AI extraction mode')
    st.write('LLM enabled' if os.getenv('OPENAI_API_KEY') else 'Local rule-based fallback')
    st.caption('Set OPENAI_API_KEY to enable optional LLM extraction.')
    page=st.radio('Navigate',['Dashboard','New Request Intake','Master Ticket Register','Notifications & Audit','Prototype Guide'])

df=all_tickets()
if page=='Dashboard':
    st.subheader(f'{role} Dashboard')
    if role=='Support':
        mine=df[df.support_owner==user]
        team=df
        handled=len(df[df.support_owner==user])
        cols=st.columns(5)
        metrics=[('Team master tickets',len(team)),('My assigned tickets',len(mine)),('Open assigned',len(mine[~mine.status.isin(['Closed','Refund Processed','Rejected'])])),('Pending information',len(mine[mine.status.isin(['Pending Information','Pending Information – Finance'])])),('SLA attention','Configurable')]
        for col,(label,val) in zip(cols,metrics): col.metric(label,val)
        st.info('You can view all team tickets. Editing is limited to your assigned Support tickets and Support-owned fields.')
        tabs=st.tabs(['My Work','Team View','Finance Visibility'])
        with tabs[0]:
            st.dataframe(mine[['master_id','booking_id','agent_name','agency_name','channel','status','pending_reason','next_action','support_owner']],use_container_width=True,hide_index=True)
        with tabs[1]:
            st.dataframe(team[['master_id','booking_id','agent_name','agency_name','channel','status','support_owner','finance_owner','updated_at']],use_container_width=True,hide_index=True)
        with tabs[2]:
            st.dataframe(team[['master_id','finance_owner','supplier_status','approved_amount','deduction_amount','payout_status','actual_paid','payout_reference']],use_container_width=True,hide_index=True)
    elif role=='Finance':
        ack_pending=df[(df.status=='Submitted to Finance') & (df.finance_ack_at.isna() | (df.finance_ack_at.astype(str).str.strip()==''))]
        cols=st.columns(5)
        metrics=[
            ('Awaiting acknowledgement',len(ack_pending)),
            ('In Finance review',len(df[df.status=='Finance Review'])),
            ('Pending supplier',len(df[(df.status=='Pending Supplier') | (df.supplier_status=='Awaiting supplier')])),
            ('Awaiting payout',len(df[df.status=='Approved – Awaiting Payout'])),
            ('Failed / pending payout',len(df[df.payout_status=='Failed']))
        ]
        for col,(label,val) in zip(cols,metrics): col.metric(label,val)
        st.warning('Finance owns refund decisions, approved amounts, deductions and payout records.')
        finance_queue=df.copy()
        finance_queue['_ack_pending']=((finance_queue.status=='Submitted to Finance') & (finance_queue.finance_ack_at.isna() | (finance_queue.finance_ack_at.astype(str).str.strip()=='')))
        finance_queue=finance_queue.sort_values(by=['_ack_pending','created_at'],ascending=[False,True]).drop(columns=['_ack_pending'])
        st.caption('Unacknowledged handoffs are displayed first for Finance review.')
        st.dataframe(finance_queue[['master_id','booking_id','agent_name','agency_name','status','finance_owner','finance_submitted_at','finance_ack_at','supplier_status','approved_amount','payout_status']],use_container_width=True,hide_index=True)
    else:
        cols=st.columns(4)
        for col,(label,val) in zip(cols,[('Master tickets',len(df)),('Open',len(df[~df.status.isin(['Closed','Refund Processed','Rejected'])])),('Processed',len(df[df.status=='Refund Processed'])),('Reopened',len(df[df.status=='Reopened – Reconsideration']))]): col.metric(label,val)
        st.dataframe(df[['master_id','booking_id','agent_name','agency_name','status','support_owner','finance_owner','channel','created_at']],use_container_width=True,hide_index=True)
    st.subheader('Ticket status distribution')
    if not df.empty: st.bar_chart(df.status.value_counts())

elif page=='New Request Intake':
    st.subheader('AI-assisted refund request intake')
    st.write('Paste an incoming email or WhatsApp message. The prototype extracts available details, flags missing information and checks for possible duplicates.')
    if st.session_state.get('intake_action_message'):
        st.success(st.session_state.pop('intake_action_message'))
    channel=st.selectbox('Source channel',['Email','WhatsApp','Phone','Portal'])
    source=st.text_area('Incoming message',height=180,placeholder='Example: Please process a refund for Booking ID BK-12345. Travel Agent ID TA-101. Passenger: Ananya Rao. Route DEL-DXB. Refund amount INR 12500. Contact: agent@example.com. Flight cancelled.')
    if st.button('Extract details and check duplicates',type='primary',disabled=not source.strip()):
        result=ai_extract(source,channel)
        st.session_state['extraction']=result
        st.session_state['source_text']=source
        st.session_state['source_channel']=channel
        # Clear previously edited field widgets so a new message cannot reuse
        # values from the last extraction.
        for field in ['booking_id','agent_id','agent_name','agency_name','agent_email',
                      'passenger','route','booking_amount','requested_amount',
                      'refund_reason','refund_type']:
            st.session_state.pop('edit_'+field,None)
        for key in ['duplicate_candidate','duplicate_verification_outcome','duplicate_verification_notes']:
            st.session_state.pop(key,None)
    if 'extraction' in st.session_state:
        x=st.session_state['extraction']; st.markdown('#### Extraction results')
        st.caption(f"Method: {x.get('method')} • Heuristic confidence indicator: {x.get('confidence',0):.0%}. This is not a calibrated probability; verify all extracted fields.")
        st.caption('Extraction evidence: Extracted = found in the message; Inferred = interpreted from context; Not provided = not found.')
        fields=['booking_id','agent_id','agent_name','agency_name','agent_email','passenger','segment','route','booking_amount','requested_amount','refund_reason','refund_type']
        labels=['Booking ID','Travel Agent ID','Agent name','Agency name','Agent email','Passenger','Flight segment','Route','Booking amount','Requested refund amount','Refund reason','Refund type']
        edited={}
        cols=st.columns(3)
        for i,(f,l) in enumerate(zip(fields,labels)):
            val=x.get(f)
            with cols[i%3]:
                edited[f]=st.text_input(l,value='' if val is None else str(val),key='edit_'+f)
        missing=[labels[fields.index(f)] for f in ['booking_id','agent_id','agent_email','passenger','route'] if not edited.get(f,'').strip()]
        if missing: st.warning('Missing information: '+', '.join(missing)+'. Ticket can still be created as Pending Information.')
        else: st.success('Minimum intake fields are present. Support should still verify the booking and agent.')
        if x.get('provenance'):
            provenance_rows=[{'Field':labels[i],'Value':edited.get(fields[i],''),'Evidence':x['provenance'].get(fields[i],'Not provided')} for i in range(len(fields))]
            st.dataframe(pd.DataFrame(provenance_rows),use_container_width=True,hide_index=True)

        current=all_tickets()
        possible=current[(current.booking_id.astype(str).str.upper()==edited['booking_id'].strip().upper()) & (current.agent_id.astype(str).str.upper()==edited['agent_id'].strip().upper())] if edited['booking_id'] and edited['agent_id'] else pd.DataFrame()

        def create_new_master_ticket(separate_claim=False, verification_notes=None):
            mid='MRT-'+str(int(datetime.now().timestamp()))[-7:]
            status='Pending Information' if missing else 'Verification Required'
            try:
                ba=float(edited['booking_amount']) if edited['booking_amount'].strip() else None
                ra=float(edited['requested_amount']) if edited['requested_amount'].strip() else None
            except ValueError:
                st.error('Amounts must be numeric.')
                return
            with conn() as c:
                now=datetime.now().isoformat(timespec='seconds')
                c.execute('''INSERT INTO tickets (master_id,created_at,original_request_at,channel,agent_id,agent_name,agency_name,agent_email,booking_id,passenger,segment,route,booking_amount,refund_type,refund_reason,requested_amount,currency,status,support_owner,finance_owner,pending_reason,next_action,extraction_method,confidence,source_text,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (mid,now,now,st.session_state['source_channel'],edited['agent_id'],edited['agent_name'] or None,edited['agency_name'] or None,edited['agent_email'],edited['booking_id'],edited['passenger'],edited['segment'],edited['route'],ba,edited['refund_type'] or 'Not Specified',edited['refund_reason'] or 'Not specified',ra,'INR',status,user,None,'Missing: '+', '.join(missing) if missing else None,'Support to verify booking and agent' if not missing else 'Contact agent for missing details',x.get('method'),x.get('confidence'),st.session_state['source_text'],now))
                child_id='RT-'+datetime.now().strftime('%Y%m%d')+'-'+uuid.uuid4().hex[:6].upper()
                summary='Original refund request' if not separate_claim else 'New refund claim; separate ticket created after duplicate verification'
                c.execute('INSERT INTO interactions VALUES (?,?,?,?,?,?,?)',(child_id,mid,now,st.session_state['source_channel'],'Inbound',summary,st.session_state['source_text']))
                details=f'Status={status}; extraction={x.get("method")}'
                if separate_claim:
                    details+=f'; separate claim verified against candidate(s) {", ".join(possible.master_id.astype(str).tolist())}; verification notes={verification_notes}'
                log(c,mid,user,'Master ticket created',details)
            st.session_state['intake_action_message']=f'Master ticket {mid} created with status: {status}.'
            st.session_state.pop('extraction',None)
            st.rerun()

        if not possible.empty:
            st.warning('Potential duplicate detected. The match is based on the same Travel Agent ID and Booking ID only. This does not prove the passenger, segment or refund claim is the same. Verify those details before deciding.')
            st.dataframe(possible[['master_id','passenger','segment','status','created_at']],use_container_width=True,hide_index=True)
            st.markdown('#### Resolve potential duplicate')
            candidate_ids=possible.master_id.astype(str).tolist()
            selected_master=st.selectbox('Existing master ticket to review',candidate_ids,key='duplicate_candidate')
            verification_outcome=st.radio(
                'Support verification outcome',
                ['Not verified yet','Same passenger, segment and refund claim','Different passenger, segment or refund claim'],
                key='duplicate_verification_outcome'
            )
            verification_notes=st.text_area(
                'Verification notes (record what was checked in the booking record)',
                key='duplicate_verification_notes',
                placeholder='Example: Checked booking record; same passenger reference, same flight segment and same cancellation/refund claim.'
            )
            st.caption('Linking adds a child interaction to the selected master ticket. It does not create another Finance processing record or reset the original request date.')
            target=possible[possible.master_id.astype(str)==selected_master].iloc[0]
            if target.status in ['Closed','Rejected']:
                st.info('This master ticket is closed or rejected. A verified same-claim follow-up will reopen it as Reopened – Reconsideration, preserving the previous decision in audit history.')
            can_link=(verification_outcome=='Same passenger, segment and refund claim' and bool(verification_notes.strip()) and role=='Support' and str(target.support_owner)==str(user))
            if role=='Support' and str(target.support_owner)!=str(user):
                st.warning('Only the assigned Support owner can link a follow-up to this ticket in the current demo permissions.')
            if st.button('Link as follow-up to existing ticket',type='primary',disabled=not can_link):
                child_id='RT-'+datetime.now().strftime('%Y%m%d')+'-'+uuid.uuid4().hex[:6].upper()
                now=datetime.now().isoformat(timespec='seconds')
                with conn() as c:
                    fresh=c.execute('SELECT * FROM tickets WHERE master_id=?',(selected_master,)).fetchone()
                    if fresh is None:
                        st.error('The selected master ticket could not be found. Refresh and check the register.')
                        st.stop()
                    if role=='Support' and fresh['support_owner']!=user:
                        st.error('The selected ticket is no longer assigned to you. Ask the current owner to verify and link this follow-up.')
                        st.stop()
                    previous_status=fresh['status']
                    next_status='Reopened – Reconsideration' if previous_status in ['Closed','Rejected'] else previous_status

                    # Enrich only blank master-ticket fields from this verified follow-up.
                    # Never overwrite existing values or Finance-owned decisions.
                    enrichment_candidates={
                        'agent_name':edited.get('agent_name'),
                        'agency_name':edited.get('agency_name'),
                        'agent_email':edited.get('agent_email'),
                        'passenger':edited.get('passenger'),
                        'segment':edited.get('segment'),
                        'route':edited.get('route'),
                        'refund_type':edited.get('refund_type'),
                        'refund_reason':edited.get('refund_reason'),
                    }
                    for amount_field in ['booking_amount','requested_amount']:
                        raw_value=edited.get(amount_field,'').strip()
                        if raw_value:
                            try:
                                enrichment_candidates[amount_field]=float(raw_value.replace(',',''))
                            except ValueError:
                                st.error(f'{amount_field.replace("_"," ").title()} must be numeric before linking.')
                                st.stop()
                    enriched_fields=[]
                    conflicting_fields=[]
                    assignments=[]
                    parameters=[]
                    for field_name,new_value in enrichment_candidates.items():
                        if new_value is None or not str(new_value).strip() or str(new_value).strip().casefold() in {'not specified','not provided','none','nan'}:
                            continue
                        old_value=fresh[field_name]
                        if is_blank_value(old_value):
                            assignments.append(f'{field_name}=?')
                            parameters.append(new_value)
                            enriched_fields.append(field_name)
                        elif str(old_value).strip().casefold()!=str(new_value).strip().casefold():
                            conflicting_fields.append(field_name)
                    if next_status!=previous_status:
                        assignments.append('status=?')
                        parameters.append(next_status)
                    assignments.append('updated_at=?')
                    parameters.append(now)
                    parameters.append(selected_master)
                    c.execute(f"UPDATE tickets SET {', '.join(assignments)} WHERE master_id=?",parameters)

                    summary='Follow-up linked; same passenger, segment and refund claim verified'
                    c.execute('INSERT INTO interactions VALUES (?,?,?,?,?,?,?)',(child_id,selected_master,now,st.session_state['source_channel'],'Inbound',summary,st.session_state['source_text']))
                    log(c,selected_master,user,'Follow-up interaction linked',
                        f'Child Interaction ID={child_id}; channel={st.session_state["source_channel"]}; previous status={previous_status}; current status={next_status}; verification notes={verification_notes}; original request date preserved')
                    if enriched_fields:
                        log(c,selected_master,user,'Master ticket enriched from verified follow-up',
                            'Previously blank fields populated: '+', '.join(enriched_fields))
                    if conflicting_fields:
                        log(c,selected_master,user,'Follow-up field differences flagged',
                            'Existing master-ticket values were not overwritten for: '+', '.join(conflicting_fields))
                st.session_state['intake_action_message']=f'Follow-up {child_id} linked to {selected_master}. Master status: {next_status}. Original request date preserved.'
                st.session_state.pop('extraction',None)
                st.rerun()

            can_create_separate=(verification_outcome=='Different passenger, segment or refund claim' and bool(verification_notes.strip()) and role=='Support')
            if st.button('Create separate master ticket',disabled=not can_create_separate):
                create_new_master_ticket(separate_claim=True,verification_notes=verification_notes)
        else:
            if st.button('Create master ticket',type='primary'):
                create_new_master_ticket()


elif page=='Master Ticket Register':
    st.subheader('Master ticket register')
    search=st.text_input('Search by Master Ticket ID, Booking ID, Agent ID or agent name')
    view=df.copy()
    if search:
        mask=False
        for col in ['master_id','booking_id','agent_id','agent_name','agency_name']:
            mask=mask | view[col].astype(str).str.contains(search,case=False,na=False)
        view=view[mask]
    st.dataframe(view[['master_id','booking_id','agent_name','agency_name','agent_id','channel','status','support_owner','finance_owner','pending_reason','next_action','updated_at']],use_container_width=True,hide_index=True)
    if not view.empty:
        chosen=st.selectbox('Open master ticket',view.master_id.tolist())
        row=view[view.master_id==chosen].iloc[0]
        st.markdown(f'### {chosen} — {row.status}')
        a,b,c=st.columns(3)
        a.write('**Agent / Agency**'); a.write(f"{display_value(row.agent_name)} ({display_value(row.agent_id)})"); a.write(f"Agency: {display_value(row.agency_name)}"); a.write(display_value(row.agent_email))
        b.write('**Booking**'); b.write(display_value(row.booking_id)); b.write(display_value(row.passenger)); b.write(f"Route: {display_value(row.route)}"); b.write(f"Segment: {display_value(row.segment)}"); b.write(f"Total booking amount: {money(row.booking_amount)}")
        c.write('**Request**'); c.write(display_value(row.channel)); c.write(display_value(row.refund_reason)); c.write(f"Requested refund amount: {money(row.requested_amount)}"); c.write(f"Refund type: {display_value(row.refund_type)}")
        st.markdown('#### Finance processing (read-only to Support)')
        st.json({'Finance owner':row.finance_owner,'Supplier status':row.supplier_status,'Approved amount':None if pd.isna(row.approved_amount) else row.approved_amount,'Deduction':None if pd.isna(row.deduction_amount) else row.deduction_amount,'Payout status':row.payout_status,'Actual paid':None if pd.isna(row.actual_paid) else row.actual_paid,'Payout reference':row.payout_reference})
        with conn() as c:
            interactions=pd.read_sql_query('SELECT interaction_id,created_at,channel,direction,summary,source_text FROM interactions WHERE master_id=? ORDER BY created_at DESC',c,params=(chosen,))
            audits=pd.read_sql_query('SELECT created_at,actor,action,details FROM audit WHERE master_id=? ORDER BY created_at DESC',c,params=(chosen,))
        t1,t2=st.tabs(['Interactions','Audit history'])
        with t1:
            st.dataframe(interactions[['interaction_id','created_at','channel','direction','summary']],use_container_width=True,hide_index=True)
            st.markdown('#### Original message and interaction content')
            for _, interaction in interactions.iterrows():
                title=f"{interaction['created_at']} • {interaction['channel']} • {interaction['summary']}"
                with st.expander(title):
                    st.text(interaction['source_text'] or 'No message content was stored for this interaction.')
        with t2: st.dataframe(audits,use_container_width=True,hide_index=True)
        st.divider(); st.markdown('#### Authorized actions')
        if role=='Support' and row.support_owner==user:
            support_status_options=[s for s in STATUSES if s in ['Verification Required','Pending Information','Ready for Finance','Submitted to Finance','Pending Information – Finance','Closed','Reopened – Reconsideration']]
            if row.status not in support_status_options:
                st.info(f'This ticket is currently in the Finance-owned status "{row.status}". Support can view the Finance workflow but cannot change its status here.')
            else:
                with st.form('support_update'):
                    support_status_index=support_status_options.index(row.status)
                    new_status=st.selectbox('Support status',support_status_options,index=support_status_index)
                    pending=st.text_input('Pending reason',value='' if pd.isna(row.pending_reason) else str(row.pending_reason))
                    next_action=st.text_input('Next action',value='' if pd.isna(row.next_action) else str(row.next_action))
                    if st.form_submit_button('Save Support update'):
                        if new_status=='Closed' and row.status not in ['Refund Processed','Rejected']:
                            st.error('Closure blocked: Finance outcome must be recorded before Support closes the master ticket.')
                        elif new_status=='Submitted to Finance' and row.status!='Ready for Finance':
                            st.error('Complete Support verification and move the ticket to Ready for Finance before submitting it to Finance.')
                        elif new_status=='Submitted to Finance' and any(is_blank_value(getattr(row,field)) for field in ['booking_id','agent_id','agent_name','agent_email','passenger','route']):
                            required_labels={'booking_id':'Booking ID','agent_id':'Travel Agent ID','agent_name':'Agent name','agent_email':'Agent email','passenger':'Passenger','route':'Route'}
                            missing_handoff=[label for field,label in required_labels.items() if is_blank_value(getattr(row,field))]
                            st.error('Finance handoff blocked. Collect the following required information first: '+', '.join(missing_handoff)+'.')
                        else:
                            now=datetime.now().isoformat(timespec='seconds')
                            with conn() as c:
                                if new_status=='Submitted to Finance':
                                    c.execute('UPDATE tickets SET status=?,pending_reason=?,next_action=?,finance_submitted_at=?,finance_ack_at=NULL,finance_owner=NULL,updated_at=? WHERE master_id=?',(new_status,pending,next_action,now,now,chosen))
                                    log(c,chosen,user,'Refund request submitted to Finance',f'Finance submitted at={now}; pending reason={pending}; next action={next_action}; awaiting Finance acknowledgement')
                                else:
                                    c.execute('UPDATE tickets SET status=?,pending_reason=?,next_action=?,updated_at=? WHERE master_id=?',(new_status,pending,next_action,now,chosen))
                                    log(c,chosen,user,'Support update',f'{new_status}; {pending}; {next_action}')
                            st.success('Refund request submitted to Finance. Awaiting Finance acknowledgement.' if new_status=='Submitted to Finance' else 'Support update saved.')
                            st.rerun()
        elif role=='Finance':
            if row.status=='Submitted to Finance' and is_blank_value(row.finance_ack_at):
                st.info('This refund request has been submitted by Support and is awaiting Finance acknowledgement.')
                st.write(f"Submitted at: {display_value(row.finance_submitted_at)}")
                if st.button('Acknowledge Finance handoff',type='primary',key=f'ack_{chosen}'):
                    now=datetime.now().isoformat(timespec='seconds')
                    with conn() as c:
                        current=c.execute('SELECT status,finance_ack_at FROM tickets WHERE master_id=?',(chosen,)).fetchone()
                        if current is None or current['status']!='Submitted to Finance' or not is_blank_value(current['finance_ack_at']):
                            st.warning('This handoff has already been acknowledged or its status has changed. Refresh the ticket.')
                            st.stop()
                        c.execute("UPDATE tickets SET status='Finance Review',finance_owner=?,finance_ack_at=?,updated_at=? WHERE master_id=?",(user,now,now,chosen))
                        log(c,chosen,user,'Finance handoff acknowledged',f'Finance owner={user}; submitted at={display_value(row.finance_submitted_at)}; acknowledged at={now}')
                    st.success('Finance handoff acknowledged. You now own this ticket for review.')
                    st.rerun()
            else:
                with st.form('finance_update'):
                    finance_status=st.selectbox('Finance status',['Finance Review','Pending Supplier','Pending Approval','Pending Information – Finance','Refund Approved','Approved – Awaiting Payout','Refund Processed','Rejected'],index=0)
                    supplier=st.selectbox('Supplier confirmation',['Not started','Awaiting supplier','Confirmed','Not applicable'])
                    approved=st.text_input('Approved refund amount (INR)',value='' if pd.isna(row.approved_amount) else str(row.approved_amount))
                    deduction=st.text_input('Deduction amount (INR)',value='' if pd.isna(row.deduction_amount) else str(row.deduction_amount))
                    payout=st.selectbox('Payout status',['Not initiated','Processing','Processed','Failed'])
                    paid=st.text_input('Actual amount paid (INR)',value='' if pd.isna(row.actual_paid) else str(row.actual_paid))
                    pref=st.text_input('Payout transaction reference',value='' if pd.isna(row.payout_reference) else str(row.payout_reference))
                    reason=st.text_input('Decision / deduction / rejection remarks')
                    if st.form_submit_button('Save Finance decision'):
                        try:
                            av=float(approved) if approved.strip() else None
                            dv=float(deduction) if deduction.strip() else None
                            pv=float(paid) if paid.strip() else None
                        except ValueError:
                            st.error('Amounts must be numeric.')
                            st.stop()
                        if finance_status=='Refund Processed' and (pv is None or not pref.strip()):
                            st.error('Actual amount paid and payout transaction reference are mandatory.')
                            st.stop()
                        if finance_status=='Rejected' and not reason.strip():
                            st.error('Rejection reason is mandatory.')
                            st.stop()
                        now=datetime.now().isoformat(timespec='seconds')
                        with conn() as c:
                            c.execute('UPDATE tickets SET status=?,finance_owner=?,supplier_status=?,approved_amount=?,deduction_amount=?,payout_status=?,actual_paid=?,payout_reference=?,pending_reason=?,updated_at=? WHERE master_id=?',(finance_status,user,supplier,av,dv,payout,pv,pref or None,reason or None,now,chosen))
                            log(c,chosen,user,'Finance decision',f'{finance_status}; approved={av}; payout={payout}; remarks={reason}')
                        st.success('Finance update saved.'); st.rerun()
        else:
            st.info('Manager view is read-only in this PoC.')

elif page=='Notifications & Audit':
    st.subheader('Response templates and simulated notifications')
    d=all_tickets()
    if not d.empty:
        mid=st.selectbox('Select master ticket',d.master_id.tolist())
        r=d[d.master_id==mid].iloc[0]
        template=st.selectbox('Choose response template',list(TEMPLATES))
        body=TEMPLATES[template].format(agent=r.agent_name or 'Travel Agent',booking=r.booking_id or 'your booking',missing=r.pending_reason or 'the required details',ticket=mid)
        body=st.text_area('Message preview',body,height=130)
        recipient=st.text_input('Recipient email',value='' if pd.isna(r.agent_email) else str(r.agent_email))
        if st.button('Simulate sending notification',type='primary'):
            if '@' not in recipient: st.error('Enter a valid recipient email.'); st.stop()
            with conn() as c:
                c.execute('INSERT INTO notifications VALUES (?,?,?,?,?,?,?,?)',(str(uuid.uuid4()),mid,datetime.now().isoformat(timespec='seconds'),recipient,template,body,'Simulated – not sent',user))
                c.execute('INSERT INTO interactions VALUES (?,?,?,?,?,?,?)',(str(uuid.uuid4()),mid,datetime.now().isoformat(timespec='seconds'),'Email','Outbound',template,body))
                log(c,mid,user,'Notification simulated',f'{template} to {recipient}')
            st.success('Notification recorded as simulated. No email was sent.')
    with conn() as c:
        notes=pd.read_sql_query('SELECT * FROM notifications ORDER BY created_at DESC',c)
        audit=pd.read_sql_query('SELECT * FROM audit ORDER BY created_at DESC LIMIT 100',c)
    st.markdown('#### Notification log'); st.dataframe(notes,use_container_width=True,hide_index=True)
    st.markdown('#### Recent audit log'); st.dataframe(audit,use_container_width=True,hide_index=True)

else:
    st.subheader('Prototype guide and known limitations')
    st.markdown('''
**What works in this PoC**
- Intake from pasted Email, WhatsApp, Phone or Portal text.
- Rule-based extraction without credentials; optional LLM extraction when `OPENAI_API_KEY` is configured.
- Missing-field checks, candidate duplicate flagging, master ticket creation and SQLite persistence.
- Separate Support, Finance and Manager demo views.
- Finance-owned fields are displayed read-only in Support workspace.
- Status changes, audit history, interaction history and simulated response notifications.

**Important limitations**
- Demo role selection is not production authentication. Real deployment requires SSO, server-side authorization and secure audit controls.
- Extraction confidence is a heuristic indicator, not a calibrated probability. All fields require human verification.
- Duplicate matching currently flags same Booking ID + Travel Agent ID. It does not automatically merge records; passenger/segment/claim verification remains a human decision.
- SLA thresholds are provisional and not yet enforced as operational commitments.
- Email/WhatsApp ingestion, booking-system verification, actual email delivery, payment integrations and document OCR are not connected.
- All seeded records and example agent details are synthetic.
''')
    st.code('''# Run locally\npython -m venv .venv\n# Windows: .venv\\Scripts\\activate\n# macOS/Linux: source .venv/bin/activate\npip install -r requirements.txt\nstreamlit run app.py''',language='bash')
    st.code('''# Optional LLM extraction\n# Windows PowerShell\n$env:OPENAI_API_KEY="your-key"\n# macOS/Linux\nexport OPENAI_API_KEY="your-key"\n# Optional model override\nexport OPENAI_MODEL="gpt-4.1-mini"''',language='bash')
