import {useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import {ArrowUpRight,BarChart3,Coins,ShoppingBag,TrendingUp} from 'lucide-react';
import {Link,useParams} from 'react-router-dom';
import {Bar,BarChart,CartesianGrid,Line,LineChart,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts';
import {api,date,money} from './api';
import {Empty,ErrorBox,Loading,PageHeader,Pagination} from './ui';
import {ReportEmail} from './report-email';
import './reports.css';

type NovaSales = {
 synced_at:string|null;
 sync_failed:boolean;
 periods:{month:string;revenue:number;orders_created:number}[];
};

type NovaSalesDaily = {month:string;synced_at:string;sync_failed:boolean;daily:{day:string;revenue:number}[]};

type NovaSalesDetailData = {
 month:string;
 synced_at:string;
 sync_failed:boolean;
 revenue:number;
 orders_created:number;
 sales_amount:number;
 refund_amount:number;
 cost_of_goods:number|null;
 expenses:number|null;
 operating_profit:number|null;
 categories:{category:string;revenue:number}[];
 products:{sku:string;name:string;category:string;sold:number;returned:number;sales_amount:number;refund_amount:number;revenue:number}[];
};

function monthLabel(month:string){
 const [year,number]=month.split('-');
 return number+'/'+year;
}

function askAI(month:string){
 return '/workspace?prompt='+encodeURIComponent('Phân tích doanh thu website Nova Commerce tháng '+month+'.');
}

export function NovaSalesReport(){
 const [selectedMonth,setSelectedMonth]=useState(''),[chartType,setChartType]=useState<'line'|'bar'>('line');
 const {data,isLoading,error,refetch}=useQuery({
  queryKey:['nova-sales-report'],
  queryFn:()=>api<NovaSales>('/reports/nova-sales'),
  refetchInterval:60_000,
 });
 const dailyQuery=useQuery({
  queryKey:['nova-sales-daily',selectedMonth],
  queryFn:()=>api<NovaSalesDaily>('/reports/nova-sales/'+encodeURIComponent(selectedMonth)+'/daily'),
  enabled:!!selectedMonth,
 });
 if(isLoading)return <Loading/>;
 if(!data)return <ErrorBox error={error} retry={()=>refetch()}/>;
 if(!data.synced_at)return null;

 const chartPeriods=[...data.periods].sort((a,b)=>a.month.localeCompare(b.month));
 const totalRevenue=chartPeriods.reduce((sum,p)=>sum+p.revenue,0);
 const totalOrders=chartPeriods.reduce((sum,p)=>sum+p.orders_created,0);
 const averageOrder=totalOrders?totalRevenue/totalOrders:0;
 const latest=chartPeriods.at(-1),previous=chartPeriods.at(-2);
 const selectedPeriod=chartPeriods.find(period=>period.month===selectedMonth)||null;
 const currentMonth=new Intl.DateTimeFormat('sv-SE',{year:'numeric',month:'2-digit',timeZone:'Asia/Ho_Chi_Minh'}).format(new Date());
 const latestIsCurrentMonth=latest?.month===currentMonth;
 const change=previous&&latest&&!latestIsCurrentMonth&&previous.revenue!==0?((latest.revenue-previous.revenue)/previous.revenue)*100:null;
 const formatMonth=(month:string)=>month.slice(5)+'/'+month.slice(0,4);
 const chartData=selectedMonth?dailyQuery.data?.daily||[]:chartPeriods;
 const chartGuides=<><CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="4 5"/><XAxis dataKey={selectedMonth?'day':'month'} tickFormatter={label=>selectedMonth?String(label).slice(8,10):formatMonth(String(label))} tickLine={false} axisLine={false} minTickGap={18} fontSize={11}/><YAxis tickFormatter={value=>`${Number(value)/1_000_000}tr`} tickLine={false} axisLine={false} width={48} fontSize={11}/><Tooltip labelFormatter={label=>selectedMonth?`${String(label).slice(8,10)}/${selectedMonth.slice(5,7)}/${selectedMonth.slice(0,4)}`:formatMonth(String(label))} formatter={(value:any)=>[money(Number(value)),'Doanh thu']} contentStyle={{background:'var(--surface)',border:'1px solid var(--border)',borderRadius:12}}/></>;

 return <section className="nova-report" aria-labelledby="nova-sales-heading">
  <div className="card-head">
   <div>
    <span className="nova-report-eyebrow"><span/> BÁO CÁO DOANH THU · NOVA COMMERCE</span>
    <h3 id="nova-sales-heading">Tổng quan doanh thu</h3>
    <p>Đồng bộ lúc {date(data.synced_at)} · Doanh thu đã trừ các khoản hoàn hàng</p>
   </div>
   <Link className="text-link" to="/connections">Quản lý kết nối <ArrowUpRight size={15}/></Link>
  </div>
  {data.sync_failed&&<p className="padded subtle" role="status">Lượt đồng bộ gần nhất lỗi. Đang hiển thị số liệu từ lần đồng bộ thành công ở trên.</p>}
  {data.periods.length? <>
   <div className="nova-kpis">
    <article className="nova-kpi nova-kpi-primary"><div className="nova-kpi-top"><span>Doanh thu đã ghi nhận</span><i><Coins size={18}/></i></div><strong>{money(totalRevenue)}</strong><small>{chartPeriods.length} tháng có trong dữ liệu</small></article>
    <article className="nova-kpi"><div className="nova-kpi-top"><span>Đơn được tạo</span><i><ShoppingBag size={18}/></i></div><strong>{totalOrders.toLocaleString('vi-VN')}</strong><small>Tổng số đơn trong các tháng</small></article>
    <article className="nova-kpi"><div className="nova-kpi-top"><span>Giá trị trung bình / đơn</span><i><BarChart3 size={18}/></i></div><strong>{totalOrders?money(averageOrder):'—'}</strong><small>Doanh thu ÷ số đơn được tạo</small></article>
    <article className="nova-kpi"><div className="nova-kpi-top"><span>So với tháng trước</span><i><TrendingUp size={18}/></i></div><strong className={change===null?'':change>=0?'positive':'negative'}>{change===null?(latestIsCurrentMonth?'Đang cập nhật':'—'):`${change>=0?'+':''}${change.toFixed(1)}%`}</strong><small>{latestIsCurrentMonth&&latest?`Tháng ${formatMonth(latest.month)} chưa kết thúc`:latest&&previous?`${formatMonth(latest.month)} so với ${formatMonth(previous.month)}`:'Cần thêm dữ liệu tháng'}</small></article>
   </div>
   <div className="nova-report-grid">
    <section className="nova-trend-card" aria-labelledby="nova-trend-title">
     <div className="nova-section-heading"><div><h4 id="nova-trend-title">{selectedMonth?'Doanh thu từng ngày · '+formatMonth(selectedMonth):'Xu hướng doanh thu theo tháng'}</h4><p>{selectedMonth?'Doanh thu từng ngày trong tháng · VND':'Doanh thu từng tháng · VND'}</p></div><div className="nova-chart-actions"><label className="nova-month-picker"><span>Tháng</span><select aria-label="Chọn tháng để xem chi tiết" value={selectedMonth} onChange={event=>setSelectedMonth(event.target.value)}><option value="">Tất cả tháng</option>{chartPeriods.map(period=><option key={period.month} value={period.month}>{formatMonth(period.month)}</option>)}</select></label><div className="nova-chart-types" role="group" aria-label="Kiểu biểu đồ"><button type="button" className={chartType==='line'?'active':''} aria-pressed={chartType==='line'} onClick={()=>setChartType('line')}>Đường</button><button type="button" className={chartType==='bar'?'active':''} aria-pressed={chartType==='bar'} onClick={()=>setChartType('bar')}>Cột</button></div></div></div>
     <div className="nova-chart">{selectedMonth&&dailyQuery.isLoading?<div className="nova-chart-message">Đang tải doanh thu theo ngày…</div>:selectedMonth&&dailyQuery.error?<div className="nova-chart-message error-text">Không tải được doanh thu theo ngày. Hãy thử chọn lại tháng.</div>:<ResponsiveContainer width="100%" height="100%">{chartType==='line'?<LineChart data={chartData} margin={{top:18,right:24,left:4,bottom:0}}>{chartGuides}<Line isAnimationActive={!window.matchMedia('(prefers-reduced-motion: reduce)').matches} type="monotone" dataKey="revenue" name="Doanh thu" stroke="#8177ff" strokeWidth={3} dot={selectedMonth?false:{r:4,fill:'#8177ff',stroke:'var(--surface)',strokeWidth:2}} activeDot={{r:6,fill:'#a69cff',stroke:'var(--surface)',strokeWidth:2}}/></LineChart>:<BarChart data={chartData} margin={{top:18,right:24,left:4,bottom:0}}>{chartGuides}<Bar isAnimationActive={!window.matchMedia('(prefers-reduced-motion: reduce)').matches} dataKey="revenue" name="Doanh thu" fill="#8177ff" radius={[7,7,0,0]} maxBarSize={selectedMonth?24:72}/></BarChart>}</ResponsiveContainer>}</div>
     {selectedPeriod&&<div className="nova-month-selected"><div><small>DOANH THU THÁNG {formatMonth(selectedPeriod.month)}</small><strong>{money(selectedPeriod.revenue)}</strong></div><div><small>ĐƠN ĐƯỢC TẠO</small><strong>{selectedPeriod.orders_created.toLocaleString('vi-VN')}</strong></div><Link className="btn secondary" to={'/reports/nova-sales/'+selectedPeriod.month}>Xem chi tiết tháng <ArrowUpRight size={15}/></Link></div>}
    </section>
   </div>
   <section className="nova-month-table">
    <div className="nova-section-heading"><div><h4>Chi tiết theo tháng</h4><p>Chọn một tháng để xem phân tích sản phẩm, đơn hàng và hoàn trả.</p></div><span className="nova-table-count">{data.periods.length} tháng</span></div>
    <div className="table-wrap"><table aria-label="Doanh số theo tháng từ Nova Commerce">
   <thead><tr><th scope="col">Tháng</th><th scope="col">Doanh thu ghi nhận</th><th scope="col">Đơn được tạo</th><th scope="col">Thao tác</th></tr></thead>
   <tbody>{data.periods.map(({month,revenue,orders_created})=>{
    const label=monthLabel(month);
    return <tr key={month}>
     <td>{label}</td><td>{money(revenue)}</td><td>{orders_created.toLocaleString('vi-VN')}</td>
     <td><div className="flex flex-wrap">
      <Link className="text-link" to={'/reports/nova-sales/'+month} aria-label={'Xem chi tiết doanh số tháng '+label}>Xem chi tiết</Link>
      <Link className="text-link" to={askAI(month)} aria-label={'Hỏi AI về doanh thu tháng '+label}>Hỏi AI <ArrowUpRight size={14}/></Link>
     </div></td>
    </tr>;
   })}</tbody>
   </table></div>
   </section>
  </>:<p className="padded subtle">Website chưa có kỳ doanh số đã đồng bộ.</p>}
 </section>;
}

const amount=(value:number|null)=>value===null?'Chưa đủ dữ liệu':money(value);
const quantity=(value:number)=>value.toLocaleString('vi-VN');
const pageSize=10;

export function NovaSalesDetail(){
 const {month=''}=useParams();
 const [search,setSearch]=useState(''),[page,setPage]=useState(1);
 const {data,isLoading,error,refetch}=useQuery({
  queryKey:['nova-sales-detail',month],
  queryFn:()=>api<NovaSalesDetailData>('/reports/nova-sales/'+encodeURIComponent(month)),
 });
 const back=<Link className="back-link" to="/reports">← Báo cáo</Link>;
 if(isLoading)return <>{back}<Loading/></>;
 if(!data)return <>{back}<ErrorBox error={error} retry={()=>refetch()}/></>;

 const query=search.trim().toLocaleLowerCase('vi-VN');
 const products=data.products.filter(p=>[p.sku,p.name,p.category].some(value=>value.toLocaleLowerCase('vi-VN').includes(query)));
 const activePage=Math.min(page,Math.max(1,Math.ceil(products.length/pageSize)));
 const metrics=[
  ['Doanh thu thuần',money(data.revenue)],
  ['Doanh số trước hoàn',money(data.sales_amount)],
  ['Giá trị hoàn hàng',money(data.refund_amount)],
  ['Số đơn được tạo',quantity(data.orders_created)],
  ['Giá vốn',amount(data.cost_of_goods)],
  ['Chi phí đã ghi nhận',amount(data.expenses)],
 ];
 return <>
  {back}
  <PageHeader title={'Doanh số tháng '+monthLabel(data.month)}
   description={'Nova Commerce · Đồng bộ lúc '+date(data.synced_at)}
   action={<div className="flex flex-wrap"><ReportEmail month={data.month}/><Link className="btn primary" to={askAI(data.month)}>Hỏi AI <ArrowUpRight size={16}/></Link></div>}/>
  {data.sync_failed&&<p className="padded subtle" role="status">Lượt đồng bộ gần nhất lỗi. Đang hiển thị dữ liệu từ lần đồng bộ thành công gần nhất.</p>}
  <div className="metric-grid three">{metrics.map(([label,value])=><div className="metric-card" key={label}>
   <span>{label}</span><strong className="money-value">{value}</strong>
  </div>)}</div>
  <section className="card padded note">
   <p><b>Lợi nhuận vận hành</b> {amount(data.operating_profit)}</p>
   <p>Đơn được đếm theo ngày đặt. Doanh số và hoàn hàng được ghi nhận theo ngày phát sinh, theo giờ Việt Nam.</p>
  </section>
  <section className="card">
   <div className="card-head"><h3>Doanh thu theo danh mục</h3></div>
   {data.categories.length?<div className="table-wrap"><table aria-label="Doanh thu theo danh mục">
    <thead><tr><th scope="col">Danh mục</th><th scope="col">Doanh thu thuần</th></tr></thead>
    <tbody>{data.categories.map(row=><tr key={row.category}><td>{row.category}</td><td>{money(row.revenue)}</td></tr>)}</tbody>
   </table></div>:<Empty text="Chưa có giao dịch ghi nhận trong kỳ này."/>}
  </section>
  <section className="card">
   <div className="card-head"><h3>Chi tiết theo sản phẩm</h3></div>
   {!!data.products.length&&<div className="filters"><input aria-label="Tìm sản phẩm trong báo cáo" placeholder="Tìm theo SKU, tên hoặc danh mục" value={search} onChange={e=>{setSearch(e.target.value);setPage(1)}}/></div>}
   {products.length?<><div className="table-wrap"><table aria-label="Doanh số theo sản phẩm">
    <thead><tr><th scope="col">SKU</th><th scope="col">Sản phẩm</th><th scope="col">Danh mục</th><th scope="col">Đã bán</th><th scope="col">Đã hoàn</th><th scope="col">Doanh số trước hoàn</th><th scope="col">Giá trị hoàn hàng</th><th scope="col">Doanh thu thuần</th></tr></thead>
    <tbody>{products.slice((activePage-1)*pageSize,activePage*pageSize).map(p=><tr key={p.sku}>
     <td>{p.sku}</td><td>{p.name}</td><td>{p.category}</td><td>{quantity(p.sold)}</td><td>{quantity(p.returned)}</td><td>{money(p.sales_amount)}</td><td>{money(p.refund_amount)}</td><td>{money(p.revenue)}</td>
    </tr>)}</tbody>
   </table></div><Pagination page={activePage} total={products.length} size={pageSize} onChange={setPage}/></>:<Empty text={query?'Thử một SKU, tên hoặc danh mục khác.':'Chưa có sản phẩm phát sinh doanh số hoặc hoàn hàng trong kỳ.'}/>}
  </section>
 </>;
}
