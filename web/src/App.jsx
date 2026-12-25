import React, {useCallback, useEffect, useMemo, useState} from 'react'
import {useAuth} from 'react-oidc-context'
import {
  Activity, AlertTriangle, ArrowDownToLine, ArrowRight, Check, Globe2,
  KeyRound, Layers, Link2, Loader2, LogOut, Plus, RefreshCcw, Search,
  Settings2, ShieldCheck, Sparkles, Webhook, X, Users, CircleHelp
} from 'lucide-react'
import {CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis} from 'recharts'
import GraphMap from './GraphMap'

const BASE=import.meta.env.VITE_API_BASE_URL || '/api'
const NAV=[['Overview',Activity],['Sites',Globe2],['Audits',Layers],['Search performance',Activity],['Link map',Link2],
  ['Integrations',Sparkles],['Automation',Webhook],['Feedback',CircleHelp],['Settings',Settings2]]
const date=v=>v?new Date(v).toLocaleString():'—'
const Btn=({children,onClick,secondary=false,disabled=false,type='button'})=>
  <button type={type} className={'button '+(secondary?'secondary':'')} onClick={onClick} disabled={disabled}>{children}</button>
const Badge=({children})=><span className={'badge badge-'+String(children).toLowerCase()}>{children}</span>
const Empty=({title,detail})=><div className="empty"><Layers size={24}/><strong>{title}</strong><p>{detail}</p></div>
const Input=({label,value,onChange,placeholder='',type='text'})=>
  <label className="field"><span>{label}</span><input type={type} value={value} placeholder={placeholder} onChange={e=>onChange(e.target.value)}/></label>
const Card=({children,heading})=><section className="card">{heading&&<h3>{heading}</h3>}{children}</section>

function useApi(token) {
  return useCallback(async (path,method='GET',body=null,raw=false)=>{
    if(!token)throw Error('Sign in is required')
    const response=await fetch(BASE+path,{
      method,headers:{Authorization:'Bearer '+token,...(body?{'Content-Type':'application/json'}:{})},
      ...(body?{body:JSON.stringify(body)}:{})
    })
    if(!response.ok){
      const error=await response.json().catch(()=>({detail:response.statusText}))
      throw Error(typeof error.detail==='string'?error.detail:'Request failed, HTTP '+response.status)
    }
    return raw?response:response.status===204?null:response.json()
  },[token])
}

export default function App(){
  const auth=useAuth(), api=useApi(auth.user?.access_token)
  const [view,setView]=useState('Overview')
  const [organizations,setOrganizations]=useState([])
  const [orgId,setOrgId]=useState('')
  const [orgName,setOrgName]=useState('')
  const [sites,setSites]=useState([])
  const [jobs,setJobs]=useState([])
  const [connections,setConnections]=useState([])
  const [hooks,setHooks]=useState([])
  const [keys,setKeys]=useState([])
  const [message,setMessage]=useState('')
  const [busy,setBusy]=useState(false)
  const [siteForm,setSiteForm]=useState({name:'',url:'',max_pages:100,max_depth:3,frequency:'manual',sitemap_mode:'none'})
  const [selectedSite,setSelectedSite]=useState('')
  const [keywords,setKeywords]=useState('')
  const [competitors,setCompetitors]=useState('')
  const [selectedJob,setSelectedJob]=useState(null)
  const [report,setReport]=useState(null)
  const [graph,setGraph]=useState(null)
  const [issueSearch,setIssueSearch]=useState('')
  const [severity,setSeverity]=useState('all')
  const [integrationForm,setIntegrationForm]=useState({
    provider:'wordpress',site_id:'',store:'',property_id:'',property_url:'',username:'',password:'',token:''
  })
  const [webhookUrl,setWebhookUrl]=useState('')
  const [keyName,setKeyName]=useState('Reporting API key')
  const [secret,setSecret]=useState(null)
  const [memberSub,setMemberSub]=useState('')
  const [memberRole,setMemberRole]=useState('viewer')
  const [feedbackSummary,setFeedbackSummary]=useState(null)
  const [searchSite,setSearchSite]=useState('')
  const [searchFilter,setSearchFilter]=useState('')
  const [searchTrend,setSearchTrend]=useState(null)

  const org=organizations.find(x=>x.id===orgId)
  const editor=['owner','admin','editor'].includes(org?.role)
  const admin=['owner','admin'].includes(org?.role)
  const owner=org?.role==='owner'
  const route='/v1/organizations/'+orgId
  const notify=(value)=>setMessage(value)
  const action=async(fn,success)=>{
    setBusy(true)
    try{const result=await fn();if(success)notify(success);return result}
    catch(error){notify(error.message||String(error));return null}
    finally{setBusy(false)}
  }
  const loadOrgs=useCallback(async()=>{
    const list=await api('/v1/organizations')
    setOrganizations(list)
    setOrgId(current=>list.some(x=>x.id===current)?current:list[0]?.id||'')
  },[api])
  const refresh=useCallback(async()=>{
    if(!orgId)return
    const prefix='/v1/organizations/'+orgId
    const [s,j]=await Promise.all([api(prefix+'/sites'),api(prefix+'/jobs')])
    setSites(s);setJobs(j)
    const extra=await Promise.allSettled([
      api(prefix+'/integrations'),api(prefix+'/webhooks'),api(prefix+'/keys')
    ])
    setConnections(extra[0].status==='fulfilled'?extra[0].value:[])
    setHooks(extra[1].status==='fulfilled'?extra[1].value:[])
    setKeys(extra[2].status==='fulfilled'?extra[2].value:[])
  },[orgId,api])
  useEffect(()=>{if(auth.isAuthenticated)loadOrgs().catch(e=>notify(e.message))},[auth.isAuthenticated,loadOrgs])
  useEffect(()=>{refresh().catch(e=>notify(e.message))},[refresh])
  useEffect(()=>{if(orgId&&view==='Feedback'&&['owner','admin'].includes(organizations.find(x=>x.id===orgId)?.role)){api('/v1/organizations/'+orgId+'/feedback/summary').then(setFeedbackSummary).catch(e=>notify(e.message))}},[orgId,view,api,organizations])
  const openJob=async job=>{
    setSelectedJob(job);setReport(null);setGraph(null)
    if(job.status!=='completed')return
    await action(async()=>{
      const [r,g]=await Promise.all([
        api(route+'/jobs/'+job.id+'/report'),
        api(route+'/jobs/'+job.id+'/artifact/graph.json').catch(()=>null)
      ])
      setReport(r);setGraph(g);return r
    })
  }
  const download=async(name)=>{
    if(!selectedJob)return
    await action(async()=>{
      const response=await api(route+'/jobs/'+selectedJob.id+'/artifact/'+name,'GET',null,true)
      const url=URL.createObjectURL(await response.blob())
      const anchor=document.createElement('a')
      anchor.href=url;anchor.download=name;anchor.click();URL.revokeObjectURL(url)
    })
  }
  const latest=jobs.find(j=>j.status==='completed')
  const completed=jobs.filter(j=>j.status==='completed')
  const history=completed.slice(0,16).reverse().map((job,i)=>({
    label:String(i+1),pages:job.total_pages||0,issues:job.total_issues||0
  }))
  const filtered=(report?.issues||[]).filter(item=>
    (severity==='all'||severity===item.severity)&&
    (item.url+' '+item.code+' '+item.message).toLowerCase().includes(issueSearch.toLowerCase())
  )
  const currentSite=sites.find(s=>s.id===selectedSite)
  const activeSearchSite=sites.some(s=>s.id===searchSite)?searchSite:(sites[0]?.id||'')
  useEffect(()=>{
    if(!orgId||view!=='Search performance'||!activeSearchSite)return
    let active=true
    api('/v1/organizations/'+orgId+'/sites/'+activeSearchSite+
        '/search-performance?days=90&keyword='+encodeURIComponent(searchFilter))
      .then(data=>{if(active)setSearchTrend(data)})
      .catch(error=>{if(active)notify(error.message)})
    return ()=>{active=false}
  },[orgId,view,activeSearchSite,searchFilter,api])


  if(auth.isLoading)return <div className="full-screen"><Loader2 className="spin"/> Loading secure session</div>
  if(auth.error)return <div className="full-screen"><h1>Authentication problem</h1><p>{auth.error.message}</p><Btn onClick={()=>auth.signinRedirect()}>Sign in again</Btn></div>
  if(!auth.isAuthenticated)return <div className="full-screen login"><span className="brandmark">S<span>.</span></span>
    <h1>Know exactly what to fix.</h1><p>Technical SEO, content, mobile and search health in a single workspace.</p>
    <Btn onClick={()=>auth.signinRedirect()}>Sign in securely <ArrowRight size={17}/></Btn>
    <small>OIDC authentication. No demo accounts or credentials.</small></div>

  const addOrg=async(e)=>{
    e.preventDefault()
    const created=await action(()=>api('/v1/organizations','POST',{name:orgName}),'Organisation created')
    if(created){await loadOrgs();setOrgId(created.id);setOrgName('')}
  }
  const addSite=async(e)=>{
    e.preventDefault()
    const created=await action(()=>api(route+'/sites','POST',siteForm),'Site created. Add the DNS verification record.')
    if(created){
      setSiteForm({name:'',url:'',max_pages:100,max_depth:3,frequency:'manual'})
      setSelectedSite(created.id);await refresh()
    }
  }
  const saveKeywords=async()=>{
    const list=keywords.split('\n').map(k=>k.trim()).filter(Boolean)
    if(await action(()=>api(route+'/sites/'+selectedSite,'PATCH',{keywords:list}),'Keywords saved'))await refresh()
  }
  const addConnection=async(e)=>{
    e.preventDefault()
    const f=integrationForm
    const config=f.provider==='shopify'?{store:f.store}:f.provider==='ga4'?{property_id:f.property_id}:
      f.provider==='gsc'?{property_url:f.property_url}:{}
    const credentials=f.provider==='wordpress'?(f.password?{username:f.username,application_password:f.password}:{}):
      {access_token:f.token}
    const result=await action(()=>api(route+'/integrations','POST',{
      provider:f.provider,site_id:f.site_id,config,credentials
    }),'Read-only integration connected')
    if(result){setIntegrationForm({...f,token:'',password:''});await refresh()}
  }

  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><span className="brandmark">S<span>.</span></span><div>SEO Fixer<small>WORKSPACE</small></div></div>
      <div className="overline">WORKSPACE</div>
      <nav>{NAV.map(([name,Icon])=><button key={name} className={'nav-item '+(view===name?'active':'')}
        onClick={()=>{setView(name);setMessage('')}}><Icon size={18}/>{name}</button>)}</nav>
      <div className="sidebar-bottom"><div className="safe"><ShieldCheck size={18}/>Secure, tenant-isolated</div>
        <button className="nav-item" onClick={()=>auth.signoutRedirect()}><LogOut size={18}/>Sign out</button></div>
    </aside>
    <div className="workspace">
      <header className="top"><span>SEO Fixer <b>/</b> <strong>{view}</strong></span><div>
        <select value={orgId} onChange={e=>setOrgId(e.target.value)}>
          {organizations.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}
          {!organizations.length&&<option value="">No organisation</option>}
        </select>
        <button className="icon-btn" onClick={()=>action(refresh,'Updated')}><RefreshCcw size={17}/></button>
        <span className="avatar">{auth.user?.profile?.email?.[0]?.toUpperCase()||'U'}</span></div></header>
      <main className="content">
        {message&&<div className="notice">{message}<button onClick={()=>setMessage('')}><X size={15}/></button></div>}
        {!orgId?<Card><h1>Create your organisation</h1><p>Every organisation has independent sites, reports, users and integrations.</p>
          <form onSubmit={addOrg}><Input label="Organisation name" value={orgName} onChange={setOrgName}/>
          <Btn type="submit" disabled={busy||orgName.length<2}><Plus size={16}/>Create workspace</Btn></form></Card>:null}
        {orgId&&view==='Overview'&&<section>
          <div className="heading"><div><span className="eyebrow">CONTROL CENTRE</span><h1>Overview</h1><p>All your site health signals in one place.</p></div>
            {editor&&<Btn onClick={()=>setView('Sites')}><Plus size={16}/>Add site</Btn>}</div>
          <div className="stats">{[
            ['Monitored sites',sites.length,Globe2],['Crawl jobs',jobs.length,Activity],
            ['Audited pages',completed.reduce((n,j)=>n+(j.total_pages||0),0),Layers],
            ['Total findings',completed.reduce((n,j)=>n+(j.total_issues||0),0),AlertTriangle]
          ].map(([label,value,Icon])=><div className="stat" key={label}><div><span>{label}</span><Icon size={18}/></div><strong>{value.toLocaleString()}</strong></div>)}</div>
          <div className="columns"><Card heading="Audit trends">{history.length>1?
            <ResponsiveContainer width="100%" height={260}><LineChart data={history}>
              <CartesianGrid stroke="#eee" vertical={false}/><XAxis dataKey="label"/><YAxis/><Tooltip/>
              <Line type="monotone" dataKey="issues" stroke="#ed2024" strokeWidth={2.5}/>
              <Line type="monotone" dataKey="pages" stroke="#313131" strokeWidth={2}/>
            </LineChart></ResponsiveContainer>:
            <Empty title="Trends appear after two audits" detail="Compare issue volume and pages over time."/>}</Card>
            <Card heading="Recent activity">{!jobs.length?<Empty title="No crawls yet" detail="Add and verify a domain to begin."/>:
              jobs.slice(0,7).map(job=><button className="list-row" key={job.id}
                onClick={()=>{setView('Audits');openJob(job)}}>
                <Activity size={18}/><span><strong>{sites.find(s=>s.id===job.site_id)?.name||'Site'}</strong>
                <small>{date(job.created_at)}</small></span><Badge>{job.status}</Badge></button>)}</Card></div>
        </section>}
        {orgId&&view==='Sites'&&<section>
          <div className="heading"><div><span className="eyebrow">PROJECTS</span><h1>Sites & schedules</h1><p>Verify ownership, configure crawls and manage target keywords.</p></div></div>
          <div className="columns"><Card heading="Your sites">
            {!sites.length?<Empty title="No sites yet" detail="Add an HTTPS website to begin."/>:sites.map(s=>
              <button className={'list-row '+(s.id===selectedSite?'selected':'')} key={s.id}
                onClick={()=>{setSelectedSite(s.id);setKeywords((s.keywords||[]).join('\n'));setCompetitors((s.competitors||[]).join('\n'))}}>
                <Globe2 size={20}/><span><strong>{s.name}</strong><small>{s.url}</small></span>
                <Badge>{s.verified?'Verified':'Pending'}</Badge></button>)}
          </Card><Card heading="Add a site">
            <form onSubmit={addSite} className="form">
              <Input label="Site name" value={siteForm.name} onChange={v=>setSiteForm({...siteForm,name:v})} placeholder="Primary website"/>
              <Input label="Public HTTPS URL" value={siteForm.url} onChange={v=>setSiteForm({...siteForm,url:v})} placeholder="https://example.com"/>
              <div className="fields"><Input label="Max pages" type="number" value={siteForm.max_pages} onChange={v=>setSiteForm({...siteForm,max_pages:Number(v)})}/>
                <Input label="Max depth" type="number" value={siteForm.max_depth} onChange={v=>setSiteForm({...siteForm,max_depth:Number(v)})}/></div>
              <label className="field"><span>Frequency</span><select value={siteForm.frequency} onChange={e=>setSiteForm({...siteForm,frequency:e.target.value})}>
                <option value="manual">Manual</option><option value="daily">Daily</option><option value="weekly">Weekly</option></select></label>
              <label className="field"><span>Discover pages through sitemaps</span>
                <select value={siteForm.sitemap_mode} onChange={e=>setSiteForm({...siteForm,sitemap_mode:e.target.value})}>
                  <option value="none">Disabled — links only</option>
                  <option value="generic">Standard XML sitemap</option>
                  <option value="wordpress">WordPress sitemap indexes</option>
                </select></label>
              <Btn type="submit" disabled={!editor||busy}>Create site</Btn>
            </form></Card></div>
          {currentSite&&<Card><h3>{currentSite.name}</h3><p className="muted">{currentSite.url}</p>
            {!currentSite.verified&&<div className="dns"><strong>DNS ownership verification</strong><p>Add a TXT record before starting any audit.</p>
              <small>Record name</small><code>{currentSite.verification_name}</code>
              <small>Record value</small><code>{currentSite.verification_value}</code>
              <Btn disabled={!admin||busy} onClick={async()=>{if(await action(()=>api(route+'/sites/'+currentSite.id+'/verify','POST'),
                'Site verified'))await refresh()}}>Verify DNS <ShieldCheck size={16}/></Btn></div>}
            <div className="actions"><Btn disabled={!editor||!currentSite.verified||busy}
              onClick={async()=>{if(await action(()=>api(route+'/sites/'+currentSite.id+'/crawl','POST'),
                'Crawl queued'))await refresh()}}><Activity size={16}/>Run crawl</Btn>
              <Badge>{currentSite.frequency} · {currentSite.max_pages} pages</Badge></div>
            <label className="field"><span>Target keywords (one per line)</span>
              <textarea rows={4} value={keywords} onChange={e=>setKeywords(e.target.value)}/></label>
            <Btn secondary disabled={!editor||busy} onClick={saveKeywords}>Save keywords</Btn>
            <label className="field"><span>Competitor URLs (one per line, maximum 10)</span>
              <textarea rows={3} value={competitors} onChange={e=>setCompetitors(e.target.value)}
                placeholder="https://competitor.example.com/"/></label>
            <Btn secondary disabled={!editor||busy} onClick={async()=>{
              const urls=competitors.split('\n').map(x=>x.trim()).filter(Boolean)
              if(await action(()=>api(route+'/sites/'+selectedSite,'PATCH',{competitors:urls}),'Competitor URLs saved'))await refresh()
            }}>Save competitor URLs</Btn>
          </Card>}
        </section>}
        {orgId&&view==='Audits'&&<section>
          <div className="heading"><div><span className="eyebrow">TECHNICAL INTELLIGENCE</span><h1>Crawl audits</h1><p>Review issues, export reports and improve detectors.</p></div></div>
          <div className="columns audit-columns"><Card heading="All crawls">
            {!jobs.length?<Empty title="No audits yet" detail="Run your first verified crawl."/>:
              jobs.map(job=><button className={'list-row '+(selectedJob?.id===job.id?'selected':'')}
                onClick={()=>openJob(job)} key={job.id}>
                <Layers size={18}/><span><strong>{sites.find(s=>s.id===job.site_id)?.name||'Site'}</strong>
                <small>{date(job.created_at)}</small></span><Badge>{job.status}</Badge></button>)}
          </Card><Card heading="Audit detail">
            {!selectedJob?<Empty title="Select a report" detail="Choose a completed crawl to see its findings."/>:
              selectedJob.status!=='completed'?<p>This job is {selectedJob.status}. Refresh to check progress.</p>:
              !report?<p>Loading audit report…</p>:<>
                <div className="report-stats"><div><small>Pages</small><strong>{report.total_pages||0}</strong></div>
                  <div><small>Findings</small><strong>{report.total_issues||0}</strong></div>
                  <div><small>Content pages</small><strong>{report.content_pages||0}</strong></div></div>
                <div className="actions">{['report.md','issues.csv','content.csv'].map(name=>
                  <Btn key={name} secondary onClick={()=>download(name)}><ArrowDownToLine size={14}/>{name}</Btn>)}</div>
                <div className="filters"><div><Search size={16}/><input value={issueSearch}
                  placeholder="Search URLs or issues" onChange={e=>setIssueSearch(e.target.value)}/></div>
                  <select value={severity} onChange={e=>setSeverity(e.target.value)}>
                    {['all','high','medium','low','info'].map(x=><option key={x}>{x}</option>)}</select></div>
                <div className="issue-list">{filtered.slice(0,150).map((item,i)=><div className="issue" key={i}>
                  <div><Badge>{item.severity}</Badge><strong>{item.code.replaceAll('_',' ')}</strong></div>
                  <small>{item.url}</small><p>{item.message}</p><p className="muted">{item.recommendation}</p>
                  {editor&&<button className="text-button" onClick={()=>action(()=>api(route+'/feedback','POST',{
                    job_id:selectedJob.id,issue_code:item.code,url:item.url,
                    verdict:'false_positive',note:'Flagged for manual review'
                  }),'Feedback saved; not used for model training automatically')}>Flag false positive</button>}</div>)}
                  {!filtered.length&&<Empty title="No matching issues" detail="Adjust filters to inspect other results."/>}</div>
              </>}
          </Card></div>
        </section>}
        {orgId&&view==='Search performance'&&<section>
          <div className="heading"><div><span className="eyebrow">ORGANIC SEARCH VISIBILITY</span>
            <h1>Search performance</h1><p>Historical search traffic and average position from Google Search Console.</p></div>
            <Btn secondary disabled={!admin||!activeSearchSite||busy} onClick={async()=>{
              const synced=await action(()=>api('/v1/organizations/'+orgId+'/sites/'+activeSearchSite+
                  '/search-performance/sync?days=14','POST'), 'Search Console sample synchronized')
              if(synced){
                const data=await api('/v1/organizations/'+orgId+'/sites/'+activeSearchSite+
                  '/search-performance?days=90&keyword='+encodeURIComponent(searchFilter))
                setSearchTrend(data)
              }
            }}><RefreshCcw size={16}/>Sync GSC data</Btn>
          </div>
          <Card heading="Site and keyword filters">
            <div className="fields">
              <label className="field"><span>Verified website</span><select value={activeSearchSite} onChange={e=>{setSearchSite(e.target.value);setSearchTrend(null)}}>
                {!sites.length&&<option value="">No sites</option>}
                {sites.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}
              </select></label>
              <Input label="Filter query contains" value={searchFilter} onChange={setSearchFilter}
                placeholder="e.g. coworking office"/>
            </div>
            <p className="muted">Data is a sample of the top returned GSC page/query/date rows. Average position is not a live keyword rank, and trends do not represent all website searches.</p>
          </Card>
          <div className="columns">
            <Card heading="Clicks and impressions · up to 90 days">
              {searchTrend?.daily?.length?
                <ResponsiveContainer width="100%" height={280}><LineChart data={searchTrend.daily}>
                  <CartesianGrid vertical={false} stroke="#eee"/>
                  <XAxis dataKey="date" tick={{fontSize:10}}/><YAxis tick={{fontSize:11}}/>
                  <Tooltip/><Line dataKey="clicks" stroke="#ed2024" name="Clicks" strokeWidth={2} dot={false}/>
                  <Line dataKey="impressions" name="Impressions" stroke="#5b6571" dot={false}/>
                </LineChart></ResponsiveContainer>:
                <Empty title="No Search Console history yet" detail="Connect a read-only Google Search Console integration and sync its historical data."/>}
            </Card>
            <Card heading="Average search position · lower is better">
              {searchTrend?.daily?.length?
                <ResponsiveContainer width="100%" height={280}><LineChart data={searchTrend.daily}>
                  <CartesianGrid vertical={false} stroke="#eee"/>
                  <XAxis dataKey="date" tick={{fontSize:10}}/><YAxis tick={{fontSize:11}} reversed domain={['dataMin','dataMax']}/>
                  <Tooltip/><Line dataKey="average_position" stroke="#ed2024" strokeWidth={2} dot={{r:2}} name="Impression-weighted average position"/>
                </LineChart></ResponsiveContainer>:
                <Empty title="No position data" detail="Position values come from returned Search Console impressions."/>}
            </Card>
          </div>
          <Card heading="Top search queries">
            {!searchTrend?.top_queries?.length?<Empty title="No matching queries" detail="Sync a GSC property or change your filters."/>:
              <div className="query-table"><table><thead><tr>
                <th>Query</th><th>Clicks</th><th>Impressions</th><th>CTR</th><th>Avg position</th>
              </tr></thead><tbody>{searchTrend.top_queries.map(item=><tr key={item.query}>
                <td>{item.query}</td><td>{item.clicks}</td><td>{item.impressions}</td>
                <td>{item.ctr===null?'—':(item.ctr*100).toFixed(1)+'%'}</td>
                <td>{item.average_position??'—'}</td></tr>)}</tbody></table></div>}
          </Card>
        </section>}
        {orgId&&view==='Link map'&&<section><div className="heading"><div><span className="eyebrow">SITE ARCHITECTURE</span>
          <h1>Link map</h1><p>Interactive graph of visited pages and internal links.</p></div>
          {latest&&<Btn secondary onClick={()=>openJob(latest)}>Load latest graph</Btn>}</div>
          <Card heading="Internal link graph">{graph?<GraphMap graph={graph}/>:
            <Empty title="Select a completed audit" detail="Open any completed audit to load its link graph."/>}</Card></section>}
        {orgId&&view==='Integrations'&&<section><div className="heading"><div><span className="eyebrow">CONNECTED SOURCES</span>
          <h1>Integrations</h1><p>Read-only CMS and analytics connections. No automatic content publishing.</p></div></div>
          <div className="columns"><Card heading="Connected sources">
            {!connections.length?<Empty title="No connections" detail="Connect an authorised tool to enrich SEO audits."/>:
              connections.map(row=><div className="list-row" key={row.id}><Sparkles size={18}/><span>
                <strong>{row.provider.toUpperCase()}</strong><small>{row.last_synced_at?date(row.last_synced_at):'Not synced'}</small>
                </span><Btn secondary disabled={!admin||busy} onClick={async()=>{if(await action(()=>api(route+'/integrations/'+row.id+'/sync','POST'),'Sync completed'))await refresh()}}>Sync</Btn></div>)}
          </Card><Card heading="Connect a source">
            <p className="muted">Provide an approved access token. Secrets are encrypted in the service, and are never returned again.</p>
            <form className="form" onSubmit={addConnection}>
              <label className="field"><span>Provider</span><select value={integrationForm.provider}
                onChange={e=>setIntegrationForm({...integrationForm,provider:e.target.value})}>
                {['wordpress','shopify','ga4','gsc'].map(x=><option key={x} value={x}>{x.toUpperCase()}</option>)}</select></label>
              <label className="field"><span>Verified site</span><select value={integrationForm.site_id}
                onChange={e=>setIntegrationForm({...integrationForm,site_id:e.target.value})}>
                <option value="">Select site</option>{sites.filter(s=>s.verified).map(s=>
                  <option value={s.id} key={s.id}>{s.name}</option>)}</select></label>
              {integrationForm.provider==='shopify'&&<Input label="Shopify store" placeholder="shop.myshopify.com" value={integrationForm.store}
                onChange={v=>setIntegrationForm({...integrationForm,store:v})}/>}
              {integrationForm.provider==='ga4'&&<Input label="GA4 property ID" value={integrationForm.property_id}
                onChange={v=>setIntegrationForm({...integrationForm,property_id:v})}/>}
              {integrationForm.provider==='gsc'&&<Input label="GSC property URL" value={integrationForm.property_url}
                onChange={v=>setIntegrationForm({...integrationForm,property_url:v})}/>}
              {integrationForm.provider==='wordpress'&&<>
                <Input label="Username (optional)" value={integrationForm.username}
                  onChange={v=>setIntegrationForm({...integrationForm,username:v})}/>
                <Input label="WordPress application password (optional)" type="password" value={integrationForm.password}
                  onChange={v=>setIntegrationForm({...integrationForm,password:v})}/></>}
              {integrationForm.provider!=='wordpress'&&<Input label="Read-only access token" type="password" value={integrationForm.token}
                onChange={v=>setIntegrationForm({...integrationForm,token:v})}/>}
              <Btn type="submit" disabled={!admin||busy||!integrationForm.site_id}>Save integration</Btn>
            </form></Card></div>
        </section>}
        {orgId&&view==='Automation'&&<section><div className="heading"><div><span className="eyebrow">DEVELOPER TOOLS</span>
          <h1>Automation & API</h1><p>Scoped API keys and signed outbound crawl event notifications.</p></div></div>
          {secret&&<div className="secret"><strong>{secret.label} — copy now</strong><code>{secret.value}</code>
            <Btn secondary onClick={()=>navigator.clipboard.writeText(secret.value)}>Copy</Btn><button onClick={()=>setSecret(null)}><X size={16}/></button></div>}
          <div className="columns"><Card heading="API keys">
            {keys.map(k=><div className="list-row" key={k.id}><KeyRound size={18}/><span><strong>{k.name}</strong>
              <small>{k.prefix}… · {k.scopes.join(', ')} · {k.revoked?'Revoked':'Active'}</small></span>
              {!k.revoked&&<Btn secondary disabled={!admin} onClick={async()=>{await action(()=>api(route+'/keys/'+k.id,'DELETE'),'Revoked');refresh()}}>Revoke</Btn>}</div>)}
            <form onSubmit={async e=>{e.preventDefault();const r=await action(()=>api(route+'/keys','POST',{name:keyName,scopes:['read'],expires_in_days:90}));if(r){setSecret({label:'API key',value:r.key});refresh()}}}>
              <Input label="New read-only key" value={keyName} onChange={setKeyName}/>
              <Btn type="submit" disabled={!admin||busy}>Create API key</Btn></form>
          </Card><Card heading="Outgoing webhooks">
            {hooks.map(h=><div className="list-row" key={h.id}><Webhook size={18}/><span>
              <strong>{h.endpoint}</strong><small>{h.events.join(', ')}</small></span><Badge>{h.enabled?'Enabled':'Disabled'}</Badge></div>)}
            <form onSubmit={async e=>{e.preventDefault();const r=await action(()=>api(route+'/webhooks','POST',{
              endpoint:webhookUrl,events:['crawl.completed','crawl.failed']
            }));if(r){setSecret({label:'Webhook signing secret',value:r.signing_secret});setWebhookUrl('');refresh()}}}>
              <Input label="HTTPS webhook URL" value={webhookUrl} onChange={setWebhookUrl}
                placeholder="https://hooks.zapier.com/…"/>
              <p className="muted">Signed HMAC-SHA256 notifications for completed and failed crawls.</p>
              <Btn type="submit" disabled={!admin||busy}>Add webhook</Btn>
            </form></Card></div>
        </section>}
        {orgId&&view==='Feedback'&&<section><div className="heading"><div><span className="eyebrow">QUALITY CONTROL</span><h1>Improve detectors</h1>
          <p>Flag false positives, then review feedback before any training or rule changes.</p></div></div>
          <Card heading="Human-approved improvements"><p>Open an audit and flag a specific issue. Feedback is not automatically fed into ML training or production fixes.</p>
            {feedbackSummary&&<><p className="muted">Editorial labels submitted: {feedbackSummary.total_feedback}. These are self-selected reviews, not a measured overall precision score.</p>
              {(feedbackSummary.detectors||[]).map(d=><div className="list-row" key={d.code}>
                <AlertTriangle size={16}/><span><strong>{d.code.replaceAll('_',' ')}</strong>
                <small>{d.counts.false_positive} false-positive reports · {d.counts.true_positive} true-positive reports</small></span>
                {d.needs_review&&<Badge>Needs review</Badge>}
              </div>)}</>}
            <Btn secondary onClick={()=>setView('Audits')}>Review audit findings <ArrowRight size={16}/></Btn></Card></section>}
        {orgId&&view==='Settings'&&<section><div className="heading"><div><span className="eyebrow">ACCESS MANAGEMENT</span><h1>Settings</h1>
          <p>Manage organisation roles and account permissions.</p></div></div>
          <div className="columns"><Card heading="Organisation"><p><strong>{org?.name}</strong></p>
            <p className="muted">Your role: {org?.role}. Login uses the configured OIDC identity provider.</p>
            <p className="muted">API keys cannot administer users or grant permissions.</p></Card>
            <Card heading="Grant access">
              <form onSubmit={async e=>{e.preventDefault();const r=await action(()=>api(route+'/members','PUT',{subject:memberSub,role:memberRole}),'Member updated');if(r)setMemberSub('')}}>
                <Input label="OIDC user subject" value={memberSub} onChange={setMemberSub} placeholder="Known identity provider subject"/>
                <label className="field"><span>Role</span><select value={memberRole} onChange={e=>setMemberRole(e.target.value)}>
                  {['viewer','editor','admin'].map(r=><option key={r}>{r}</option>)}</select></label>
                <Btn type="submit" disabled={!owner||busy}>Grant role <Users size={16}/></Btn></form>
            </Card></div>
        </section>}
      </main>
    </div>
  </div>
}
