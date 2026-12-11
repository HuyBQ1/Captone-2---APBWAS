from sqlalchemy import select, update
from fastapi import HTTPException
from .models import Approval, ApprovalDecision, Inventory, InventoryMovement, Product, Workflow, WorkflowStep, ToolExecution, SystemSetting, User, Message, Notification, now
from .permissions import require
from .audit import audit
from .auth import utc
from .usage import configuration
from .workflows import emit

def decide(db,user,approval_id,body):
    require(db,user,'approvals.decide')
    if user.role not in configuration(db)['approver_roles']:
        raise HTTPException(403,'Vai trò không thuộc quy tắc phê duyệt hiện tại.')
    item=db.scalar(select(Approval).where(Approval.id==approval_id).with_for_update())
    if not item:
        raise HTTPException(404,'Không tìm thấy phê duyệt.')
    if item.status!='pending' or item.revision!=body.revision:
        raise HTTPException(409,'Phê duyệt đã thay đổi hoặc đã được xử lý. Hãy tải lại.')
    wf=db.scalar(select(Workflow).where(Workflow.id==item.workflow_id).with_for_update())
    from .agent_runtime import can_view_run
    arguments=item.arguments or {}
    targeted=(user.id in arguments.get('target_user_ids',[]) or user.role in arguments.get('target_roles',[]))
    if not wf or (not can_view_run(db,user,wf) and not targeted):raise HTTPException(404,'Không tìm thấy phê duyệt trong workspace của bạn.')
    if utc(item.expires_at)<=now():
        item.status='expired'
        wf.status='failed'
        wf.error='Phê duyệt hết hạn.'
        audit(db,user,'approval.expired',item.id,correlation=wf.id)
        emit(db,wf,'failed',{'message':wf.error})
        db.commit()
        raise HTTPException(409,'Phê duyệt đã hết hạn.')
    if wf.status!='waiting_approval' or wf.cancel_requested:
        raise HTTPException(409,'Workflow không còn chờ phê duyệt.')
    if item.user_id==user.id:
        raise HTTPException(403,'Người tạo đề xuất không được tự phê duyệt, sửa hoặc từ chối đề xuất của mình. Hãy nhờ Admin hoặc Manager khác xử lý.')
    if item.tool=='approve_document':
        if user.id not in (item.arguments or {}).get('target_user_ids',[]):
            raise HTTPException(403,'Yêu cầu tài liệu này không được gửi đến bạn.')
        if body.decision=='revision':raise HTTPException(422,'Phê duyệt tài liệu chỉ hỗ trợ duyệt hoặc từ chối.')
        if body.decision=='rejected' and not body.reason.strip():raise HTTPException(422,'Cần lý do từ chối.')
        previous_arguments=dict(item.arguments)
        item.status=body.decision
        item.approved_revision=item.revision if body.decision=='approved' else None
        wf.status='completed' if body.decision=='approved' else 'failed'
        message=(f"Tài liệu {item.arguments.get('title','')} đã được phê duyệt." if body.decision=='approved'
                 else f"Tài liệu {item.arguments.get('title','')} bị từ chối: {body.reason.strip()}")
        wf.result={**(wf.result or {}),'summary':message,'approval_status':body.decision}
        if body.decision=='rejected':wf.error=message
        emit(db,wf,wf.status,{'message':message,'approval_id':item.id})
        if wf.conversation_id:db.add(Message(conversation_id=wf.conversation_id,role='assistant',content=message))
        db.add(ApprovalDecision(approval_id=item.id,user_id=user.id,revision=body.revision,decision=body.decision,reason=body.reason,
                                arguments={'before':previous_arguments,'after':item.arguments}))
        title='Tài liệu đã được phê duyệt' if body.decision=='approved' else 'Tài liệu bị từ chối'
        if not db.scalar(select(Notification.id).where(Notification.user_id==wf.user_id,Notification.workflow_id==wf.id,Notification.kind=='approval_'+body.decision)):
            db.add(Notification(user_id=wf.user_id,workflow_id=wf.id,kind='approval_'+body.decision,title=title))
        audit(db,user,'approval.'+body.decision,item.id,{'revision':body.revision,'reason':body.reason,'type':'document'},wf.id)
        db.commit()
        return item
    inv=db.get(Inventory,item.arguments['product_id'])
    if not inv:raise HTTPException(409,'Sản phẩm không còn dữ liệu tồn kho hợp lệ.')
    previous_arguments=dict(item.arguments)
    if body.decision=='revision':
        if body.quantity is None:
            raise HTTPException(422,'Cần số lượng mới.')
        item.arguments={**item.arguments,'quantity':body.quantity,'before':inv.quantity,'version':inv.version}
        item.revision+=1
        item.approved_revision=None
    elif body.decision=='rejected':
        if not body.reason.strip():
            raise HTTPException(422,'Cần lý do từ chối.')
        item.status='rejected'
        wf.status='failed'
        wf.error='Phê duyệt bị từ chối: '+body.reason
        emit(db,wf,'failed',{'message':wf.error})
    else:
        requester=db.get(User,item.user_id)
        require(db,requester,'inventory.propose')
        if wf.agent_id:
            from .agent_runtime import assert_tool
            if requester.workspace_id!=user.workspace_id:raise HTTPException(403,'Phê duyệt ngoài workspace.')
            assert_tool(db,requester,wf,'propose_inventory_adjustment')
        toggles=db.get(SystemSetting,'tools')
        if toggles and not toggles.value.get(item.tool,True):
            raise HTTPException(409,'Công cụ áp dụng tồn kho đã bị tắt.')
        item.status='approved'
        item.approved_revision=item.revision
        wf.status='completed'
        from .shop_connection import enabled as shop_enabled
        if item.arguments.get('external_source') or shop_enabled(db):
            if inv.quantity!=item.arguments['before']:
                raise HTTPException(409,'Dữ liệu tồn kho APBWAS đã đổi. Hãy đồng bộ Nova rồi tạo đề xuất mới trước khi duyệt.')
            product=db.get(Product,inv.product_id)
            if not product or not product.sku:raise HTTPException(409,'Không tìm thấy SKU Nova của sản phẩm.')
            from .llm_models import reveal
            from .shop_connection import setting, NovaClient
            config=setting(db)
            if not config or not config.value.get('api_key_ciphertext'):
                raise HTTPException(409,'Kết nối Nova chưa có API key. Đề xuất vẫn chờ xử lý.')
            reference=f'{item.id}:r{item.revision}'
            reason='Điều chỉnh tồn kho sau khi phê duyệt trên APBWAS'
            try:
                with NovaClient(reveal(config.value['api_key_ciphertext'])) as api:
                    result=api.adjust_inventory(sku=product.sku,expected_stock=item.arguments['before'],quantity=item.arguments['quantity'],reference=reference,reason=reason)
            except ValueError as exc:
                raise HTTPException(502,str(exc)) from None
            changed=db.execute(update(Inventory).where(Inventory.product_id==inv.product_id,Inventory.quantity==item.arguments['before'])
                               .values(quantity=item.arguments['quantity'],version=Inventory.version+1))
            if changed.rowcount!=1:raise HTTPException(409,'Nova đã cập nhật nhưng bản ghi APBWAS vừa thay đổi. Đồng bộ Nova để lấy số tồn mới.')
            from .shop_connection import PREFIX
            db.add(InventoryMovement(product_id=inv.product_id,user_id=user.id,reference=PREFIX+'movement:'+str(result['movement_id']),
                                     before=item.arguments['before'],after=item.arguments['quantity'],reason=reason))
            wf.result={**wf.result,'summary':f"Đã duyệt và cập nhật Nova Commerce: {product.name}, {item.arguments['before']} → {item.arguments['quantity']} sản phẩm. APBWAS đã cập nhật theo.",'approved_revision':item.revision,'applied_revision':item.revision,'external_update':result}
            db.add(ToolExecution(workflow_id=wf.id,position=len(wf.plan),tool='apply_approved_inventory_adjustment',arguments=item.arguments,output=wf.result,duration_ms=0))
            audit(db,user,'tool.completed',wf.id,{'tool':'apply_approved_inventory_adjustment','revision':item.revision,'sku':product.sku,'quantity':item.arguments['quantity'],'duplicate':result.get('duplicate',False)})
        else:
            changed=db.execute(update(Inventory).where(Inventory.product_id==inv.product_id,Inventory.version==item.arguments['version'])
                               .values(quantity=item.arguments['quantity'],version=Inventory.version+1))
            if changed.rowcount!=1:
                raise HTTPException(409,'Tồn kho đã thay đổi. Sửa tham số để tạo revision mới trước khi duyệt.')
            db.add(InventoryMovement(product_id=inv.product_id,user_id=user.id,reference='approval:'+item.id,
                                     before=item.arguments['before'],after=item.arguments['quantity'],reason='Điều chỉnh sau phê duyệt '+item.id))
            wf.result={**wf.result,'summary':'Đã cập nhật tồn kho đúng một lần sau phê duyệt hợp lệ.','applied_revision':item.revision}
            db.add(ToolExecution(workflow_id=wf.id,position=len(wf.plan),tool='apply_approved_inventory_adjustment',arguments=item.arguments,output=wf.result,duration_ms=0))
            audit(db,user,'tool.completed',wf.id,{'tool':'apply_approved_inventory_adjustment','revision':item.revision,'arguments':item.arguments})
        emit(db,wf,'completed',wf.result)
    db.add(ApprovalDecision(approval_id=item.id,user_id=user.id,revision=body.revision,decision=body.decision,reason=body.reason,
                            arguments={'before':previous_arguments,'after':item.arguments}))
    if wf.conversation_id and body.decision in ('approved','rejected'):
        db.add(Message(conversation_id=wf.conversation_id,role='assistant',
                       content=wf.result['summary'] if body.decision=='approved' else wf.error))
    decision_titles={'approved':'Đề xuất đã được duyệt','rejected':'Đề xuất bị từ chối','revision':'Đề xuất cần chỉnh sửa'}
    notice_kind=f'approval_{body.decision}_{body.revision}'
    if not db.scalar(select(Notification.id).where(
        Notification.user_id==wf.user_id,Notification.workflow_id==wf.id,Notification.kind==notice_kind)):
        db.add(Notification(user_id=wf.user_id,workflow_id=wf.id,kind=notice_kind,title=decision_titles[body.decision]))
    audit(db,user,'approval.'+body.decision,item.id,{'revision':body.revision,'reason':body.reason,'arguments':item.arguments},wf.id)
    db.commit()
    return item
