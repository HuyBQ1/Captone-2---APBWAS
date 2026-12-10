import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {useNavigate} from 'react-router-dom';
import {Mail} from 'lucide-react';
import {api,post,Row} from './api';
import {useUser} from './main';
import {Busy,ErrorBox,Loading,Modal,useToast} from './ui';

export function ReportEmail({month,reportId}:{month?:string;reportId?:string}){
 const user=useUser(),nav=useNavigate(),toast=useToast();
 const [open,setOpen]=useState(false),[all,setAll]=useState(true),[selected,setSelected]=useState<string[]>([]);
 const [busy,setBusy]=useState(false),[key,setKey]=useState('');
 const people=useQuery({queryKey:['mail-employees'],queryFn:()=>api('/mail/employees'),enabled:open});
 if(!['mail.send','sales.read','agents.run'].every(p=>user.permissions.includes(p)))return null;
 return <>
  <button className="btn secondary" onClick={()=>{setKey(crypto.randomUUID());setOpen(true)}}><Mail size={16}/>Soạn email báo cáo</button>
  {open&&<Modal title="Chọn người nhận báo cáo" onClose={()=>{if(!busy)setOpen(false)}}>
   {people.isLoading?<Loading/>:people.error?<ErrorBox error={people.error}/>:<form onSubmit={async e=>{
    e.preventDefault();setBusy(true);
    try{
     const draft=await post('/mail/report-drafts',{month,report_id:reportId,recipient_ids:all?null:selected,idempotency_key:key});
     nav('/mail/campaigns/'+draft.id);
    }catch(error:any){toast(error.message)}finally{setBusy(false)}
   }}>
    <p>Báo cáo Excel sẽ được đính kèm vào bản nháp để bạn xem lại nội dung, danh sách người nhận và xác nhận gửi.</p>
    <label><input type="checkbox" checked={all} onChange={e=>setAll(e.target.checked)}/>Tất cả nhân viên đang hoạt động</label>
    {!all&&people.data?.items.map((u:Row)=><label key={u.id}>
     <input type="checkbox" checked={selected.includes(u.id)} onChange={e=>setSelected(e.target.checked?[...selected,u.id]:selected.filter(id=>id!==u.id))}/>
     {u.name} · {u.recipient||'Chưa có email hợp lệ'}
    </label>)}
    <button className="btn primary" disabled={busy||!all&&!selected.length}><Busy busy={busy} label="Tạo bản nháp và xem trước"/></button>
   </form>}
  </Modal>}
 </>;
}
