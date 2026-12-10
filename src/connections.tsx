import {Link} from 'react-router-dom';
import {useQuery} from '@tanstack/react-query';
import {ArrowUpRight,Mail,Plug,ShieldCheck} from 'lucide-react';
import {api} from './api';
import {useUser} from './main';
import {PageHeader} from './ui';
import {ShopConnection} from './shop-connection';

export function ConnectionIcon({kind}:{kind:string}){
 return <span className={'connection-icon '+kind} aria-hidden="true"><span className="connection-paper"><Mail size={30}/></span></span>
}

export function Connections(){
 const user=useUser();
 const canConnect=user.permissions.includes('mail.connect')||user.permissions.includes('mail.send');
 const canSend=user.permissions.includes('mail.send');
 const gmail=useQuery({queryKey:['gmail-status'],queryFn:()=>api('/mail/status'),enabled:canConnect});
 return <>
  <PageHeader eyebrow="KẾT NỐI" title="Kết nối" description="Quản lý Nova Commerce và Gmail trong workspace." action={<Link className="btn secondary" to="/workspace"><Plug size={16}/>Mở AI Workspace</Link>}/>
  <div className="connections-grid connections-grid-two">
   <ShopConnection/>
   <article className="card connection-card">
    <div className="connection-card-top"><ConnectionIcon kind="gmail"/><span className={'connection-state '+(gmail.data?.connected?'online':'')}>{!canConnect?'Cần quyền kết nối':gmail.isError?'Chưa tải được trạng thái':gmail.isLoading?'Đang kiểm tra…':gmail.data?.connected?'Đã kết nối':'Chưa kết nối'}</span></div>
    <h2>Gmail</h2><span className="connection-mode">TÀI KHOẢN GOOGLE</span>
    <p>{canSend?'Kết nối Gmail để soạn và gửi email cho nhân viên. Xem trước nội dung, người nhận và theo dõi từng lượt gửi.':'Kết nối Gmail cá nhân. Bạn chỉ được gửi thư thử đến chính mình; chưa có quyền gửi thư cho người khác hoặc gửi hàng loạt.'}</p>
    {gmail.data?.connected&&<small className="connection-account">{gmail.data.email}</small>}
    <div className="connection-card-actions">{canConnect?<><Link className="btn primary" to="/mail"><Mail size={16}/>Quản lý Gmail</Link>{canSend&&<Link className="text-link" to="/mail/employees">Soạn email <ArrowUpRight size={15}/></Link>}</>:<span className="subtle">Liên hệ Admin để được cấp quyền kết nối Gmail.</span>}</div>
   </article>
  </div>
  <div className="connections-note"><ShieldCheck size={20}/><p>Nova Commerce đồng bộ sản phẩm, tồn kho và giao dịch. Gmail dùng để soạn và gửi email theo quyền được cấp.</p></div>
 </>
}
