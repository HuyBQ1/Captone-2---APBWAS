import {useState} from 'react';
import {useQueryClient} from '@tanstack/react-query';
import {post,Row} from './api';
import {useUser} from './main';
import {Busy,useToast} from './ui';

export function AnalysisRetry({workflow,onQueued}:{workflow:Row;onQueued?:(w:Row)=>void}){
 const user=useUser(),toast=useToast(),client=useQueryClient(),[busy,setBusy]=useState(false);
 if(workflow.user_id!==user.id||workflow.status!=='completed'||workflow.result?.business_analysis?.status!=='unavailable')return null;
 return <button className="btn secondary" disabled={busy} onClick={async()=>{
  setBusy(true);
  try{
   const queued=await post('/workflows/'+workflow.id+'/retry-analysis');
   onQueued?.(queued);
   await client.invalidateQueries({queryKey:['workflow',workflow.id]});
   await client.invalidateQueries({queryKey:['workspace-workflow',workflow.id]});
   toast('Đã xếp hàng thử lại phần trả lời AI.');
  }catch(error:any){toast(error.message)}finally{setBusy(false)}
 }}><Busy busy={busy} label="Thử lại trả lời AI"/></button>;
}
