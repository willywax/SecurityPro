import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, Check, Loader2, Plus, Trash2, Users } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '../components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../components/ui/select';
import dailyLogService from '@/services/dailyLogService';
import siteService from '@/services/siteService';
import allocationService from '@/services/allocationService';

const today = () => new Date().toISOString().slice(0, 10);
const ASSIGNMENTS = [{value:'morning',label:'Morning only'},{value:'evening',label:'Evening only'},{value:'both',label:'Both shifts (full day)'}];
const ATTENDANCE = [{value:'present',label:'Present ✓'},{value:'absent',label:'Absent ✗'},{value:'late',label:'Late ⏱'},{value:'left_early',label:'Left Early ↩'}];
const emptyIncident = () => ({ _key: crypto.randomUUID(), incident_type:'', description:'', severity:'low', reported_by:'' });

export default function SubmitDailyLogPage() {
  const navigate=useNavigate(), queryClient=useQueryClient(); const [params]=useSearchParams();
  const [form,setForm]=useState({site_id:params.get('site_id')||'',log_date:params.get('date')||today(),overall_status:'normal',notes:''});
  const [shift,setShift]=useState(params.get('shift')||'morning'); const [attendance,setAttendance]=useState([]); const [incidents,setIncidents]=useState([]);
  const sitesQ=useQuery({queryKey:['sites','all'],queryFn:()=>siteService.getAll()}); const sites=sitesQ.data?.data||[];
  const guardsQ=useQuery({queryKey:['site-guards',form.site_id],queryFn:()=>allocationService.getSiteGuards(form.site_id),enabled:!!form.site_id});
  const checkQ=useQuery({queryKey:['daily-log-check',form.site_id,form.log_date],queryFn:()=>dailyLogService.check(form.site_id,form.log_date),enabled:!!form.site_id&&!!form.log_date});
  const existing=checkQ.data;

  useEffect(()=>{
    if(existing){
      setForm(f=>({...f,overall_status:existing.overall_status,notes:existing.notes||''}));
      setAttendance(existing.attendance.map(a=>({...a})));
      setIncidents(existing.incidents.map(i=>({...i,_key:i.id})));
      if(existing.morning_submitted&&!existing.evening_submitted)setShift('evening');
      if(existing.evening_submitted&&!existing.morning_submitted)setShift('morning');
    } else if(guardsQ.data){
      setAttendance(guardsQ.data.map(g=>({employee_id:g.employee_id,employee_name:g.employee_name,guard_no:g.guard_no,shift_assignment:'both',morning_status:'present',evening_status:'present',morning_notes:'',evening_notes:''})));
      setIncidents([]);
    }
  },[existing,guardsQ.data,form.site_id,form.log_date]);

  const mutation=useMutation({mutationFn:dailyLogService.submit,onSuccess:data=>{
    queryClient.invalidateQueries({queryKey:['daily-logs']}); queryClient.setQueryData(['daily-log-check',form.site_id,form.log_date],data);
    if(data.log_status==='complete'){toast.success(`Daily log complete for ${data.site_name} on ${data.log_date}`);navigate(`/daily-logs/${data.id}`);}
    else {toast.success(`${shift==='morning'?'Morning':'Evening'} shift saved ✓`);setShift(shift==='morning'?'evening':'morning');}
  },onError:e=>toast.error(e?.response?.data?.detail||'Failed to save shift')});

  const setAssignment=(i,value)=>setAttendance(a=>a.map((x,n)=>n===i?{...x,shift_assignment:value,morning_status:value==='evening'?'na':x.morning_status==='na'?'present':x.morning_status,evening_status:value==='morning'?'na':x.evening_status==='na'?'present':x.evening_status}:x));
  const setField=(i,key,value)=>setAttendance(a=>a.map((x,n)=>n===i?{...x,[key]:value}:x));
  const shiftSubmitted=shift==='morning'?existing?.morning_submitted:existing?.evening_submitted;
  const counts=useMemo(()=>attendance.reduce((r,a)=>{const s=a[`${shift}_status`];r[s]=(r[s]||0)+1;return r;},{present:0,absent:0,late:0,left_early:0,na:0}),[attendance,shift]);
  const submit=()=>mutation.mutate({...form,shift_being_submitted:shift,attendance:attendance.map(({employee_id,shift_assignment,morning_status,evening_status,morning_notes,evening_notes})=>({employee_id,shift_assignment,morning_status,evening_status,morning_notes:morning_notes||null,evening_notes:evening_notes||null})),incidents:incidents.filter(i=>i.incident_type&&i.description).map(({incident_type,description,severity,reported_by})=>({incident_type,description,severity,reported_by:reported_by||null}))});
  const selectedSite=sites.find(s=>s.id===form.site_id);

  return <div className="max-w-5xl mx-auto space-y-5">
    <div><h1 className="text-2xl font-bold text-slate-900">Submit Daily Log</h1><p className="text-sm text-slate-500">One daily log with morning and evening shifts</p></div>
    <Card><CardHeader><CardTitle className="text-base">Log Details</CardTitle></CardHeader><CardContent className="grid md:grid-cols-2 gap-4">
      <div><label className="text-sm font-medium">Site</label><Select value={form.site_id} onValueChange={v=>setForm(f=>({...f,site_id:v}))}><SelectTrigger><SelectValue placeholder="Select site"/></SelectTrigger><SelectContent>{sites.map(s=><SelectItem key={s.id} value={s.id}>{s.site_name}</SelectItem>)}</SelectContent></Select></div>
      <div><label className="text-sm font-medium">Date</label><input className="w-full h-10 border rounded-md px-3" type="date" value={form.log_date} onChange={e=>setForm(f=>({...f,log_date:e.target.value}))}/></div>
      <div><label className="text-sm font-medium">Overall status</label><Select value={form.overall_status} onValueChange={v=>setForm(f=>({...f,overall_status:v}))}><SelectTrigger><SelectValue/></SelectTrigger><SelectContent>{['normal','incident','critical'].map(x=><SelectItem key={x} value={x}>{x[0].toUpperCase()+x.slice(1)}</SelectItem>)}</SelectContent></Select></div>
      <div><label className="text-sm font-medium">Notes</label><input className="w-full h-10 border rounded-md px-3" value={form.notes} onChange={e=>setForm(f=>({...f,notes:e.target.value}))}/></div>
    </CardContent></Card>
    {checkQ.isLoading&&<div className="flex gap-2 text-slate-500"><Loader2 className="animate-spin"/>Checking existing log…</div>}
    {existing&&<div className={`rounded-lg border p-4 ${existing.log_status==='complete'?'bg-emerald-50 border-emerald-200':'bg-amber-50 border-amber-200'}`}>
      <p className="font-medium">{existing.log_status==='complete'?'✅ Log for this day is complete.':'⚠️ Log for this day is incomplete.'}</p>
      <p className="text-sm mt-1">Morning {existing.morning_submitted?'✓':'pending'} · Evening {existing.evening_submitted?'✓':'pending'}</p>
      {existing.log_status==='complete'&&<div className="mt-3 flex gap-2"><Button onClick={()=>navigate(`/daily-logs/${existing.id}`)}>View Log</Button><Button variant="outline" onClick={()=>setForm(f=>({...f,site_id:''}))}>Submit Another</Button></div>}
    </div>}
    {form.site_id&&existing?.log_status!=='complete'&&<>
      <div className="grid grid-cols-2 gap-2"><Button variant={shift==='morning'?'default':'outline'} onClick={()=>setShift('morning')}>Morning Shift {existing?.morning_submitted&&<Check className="ml-2 w-4"/>}</Button><Button variant={shift==='evening'?'default':'outline'} onClick={()=>setShift('evening')}>Evening Shift {existing?.evening_submitted&&<Check className="ml-2 w-4"/>}</Button></div>
      <Card><CardHeader><div className="flex justify-between"><CardTitle className="text-base capitalize">{shift} Shift Attendance</CardTitle><span className="text-sm text-slate-500">{attendance.length} guards shown</span></div></CardHeader><CardContent className="p-0 overflow-x-auto">
        {guardsQ.isLoading?<div className="p-10 text-center"><Loader2 className="animate-spin mx-auto"/></div>:attendance.length===0?<div className="p-10 text-center text-slate-500"><Users className="mx-auto mb-2"/>No allocated guards</div>:<table className="w-full text-sm"><thead className="bg-slate-50"><tr>{['Guard','Guard No','Shift Today','Status','Notes'].map(x=><th key={x} className="text-left px-4 py-3">{x}</th>)}</tr></thead><tbody>{attendance.map((a,i)=>{const inactive=a.shift_assignment===(shift==='morning'?'evening':'morning');const both=a.shift_assignment==='both';return <tr key={a.employee_id} className={`border-t ${inactive?'bg-slate-100 text-slate-400 italic':both?'bg-blue-50':''}`}><td className="px-4 py-3 font-medium">{a.employee_name}</td><td className="px-4">{a.guard_no||'—'}</td><td className="px-4"><Select disabled={shiftSubmitted} value={a.shift_assignment} onValueChange={v=>setAssignment(i,v)}><SelectTrigger className="w-44"><SelectValue/></SelectTrigger><SelectContent>{ASSIGNMENTS.map(x=><SelectItem key={x.value} value={x.value}>{x.label}</SelectItem>)}</SelectContent></Select></td><td className="px-4">{inactive?<span>N/A — {shift==='morning'?'Evening':'Morning'} shift</span>:<Select disabled={shiftSubmitted} value={a[`${shift}_status`]} onValueChange={v=>setField(i,`${shift}_status`,v)}><SelectTrigger className="w-36"><SelectValue/></SelectTrigger><SelectContent>{ATTENDANCE.map(x=><SelectItem key={x.value} value={x.value}>{x.label}</SelectItem>)}</SelectContent></Select>}</td><td className="px-4"><input disabled={inactive||shiftSubmitted} className="h-9 border rounded px-2 disabled:bg-slate-100" value={a[`${shift}_notes`]||''} onChange={e=>setField(i,`${shift}_notes`,e.target.value)} placeholder="Optional"/></td></tr>})}</tbody></table>}
        <div className="p-4 bg-slate-50 border-t capitalize">{shift} shift: {counts.present} present | {counts.absent} absent | {counts.late} late | {counts.na} other shift only</div>
      </CardContent></Card>
      <Card><CardHeader><div className="flex justify-between"><CardTitle className="text-base">Incidents</CardTitle><Button size="sm" variant="outline" onClick={()=>setIncidents(x=>[...x,emptyIncident()])}><Plus className="w-4 mr-1"/>Add</Button></div></CardHeader><CardContent className="space-y-3">{!incidents.length?<p className="text-sm text-slate-500">No incidents reported.</p>:incidents.map((x,i)=><div key={x._key||x.id} className="grid md:grid-cols-[180px_1fr_100px_32px] gap-2"><Select value={x.incident_type} onValueChange={v=>setIncidents(a=>a.map((z,n)=>n===i?{...z,incident_type:v}:z))}><SelectTrigger><SelectValue placeholder="Type"/></SelectTrigger><SelectContent>{['guard_absent','theft','complaint','injury','misconduct','other'].map(v=><SelectItem key={v} value={v}>{v.replace('_',' ')}</SelectItem>)}</SelectContent></Select><input className="border rounded px-3" placeholder="Description" value={x.description} onChange={e=>setIncidents(a=>a.map((z,n)=>n===i?{...z,description:e.target.value}:z))}/><Select value={x.severity} onValueChange={v=>setIncidents(a=>a.map((z,n)=>n===i?{...z,severity:v}:z))}><SelectTrigger><SelectValue/></SelectTrigger><SelectContent>{['low','medium','high'].map(v=><SelectItem key={v} value={v}>{v}</SelectItem>)}</SelectContent></Select><button onClick={()=>setIncidents(a=>a.filter((_,n)=>n!==i))}><Trash2 className="w-4 text-red-500"/></button></div>)}</CardContent></Card>
      <div className="flex justify-end"><Button disabled={mutation.isPending||shiftSubmitted} onClick={submit}>{mutation.isPending?<Loader2 className="animate-spin mr-2"/>:<Check className="mr-2 w-4"/>}{shiftSubmitted?`${shift} already saved`:`Save ${shift} Shift`}</Button></div>
    </>}
  </div>;
}
