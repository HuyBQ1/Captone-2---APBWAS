from fastapi import HTTPException
from .models import Role, User, Workflow, Agent
from sqlalchemy import select, or_

DEFAULT_PERMISSIONS = {
    'Admin': ['business.manage','sales.read','inventory.read','inventory.propose','documents.read','documents.write','approvals.decide','audit.read','users.manage','settings.manage'],
    'Manager': ['sales.read','inventory.read','inventory.propose','documents.read','documents.write','approvals.decide','audit.read'],
    'Employee': ['inventory.read','inventory.propose','documents.read','mail.send'],
}
for _role,_permissions in DEFAULT_PERMISSIONS.items():
    _permissions.extend(['agents.run','mail.connect'])
    if _role in ('Admin','Manager'):_permissions.extend(['agents.manage','mail.send'])

# The global Admin can assign any registered permission to any role. The same
# catalog is used by the API and UI so a permission granted here is effective.
ALL_PERMISSIONS=frozenset(p for values in DEFAULT_PERMISSIONS.values() for p in values)
ROLE_LIMITS={role:ALL_PERMISSIONS for role in DEFAULT_PERMISSIONS}
PRIMARY_BUSINESS={'business.manage','sales.read','inventory.read','inventory.propose','approvals.decide'}

def permissions(db, user):
    # Long-lived workers must not authorize from an old identity-map snapshot.
    fresh=db.get(User,user.id,populate_existing=True) if user and user.id else None
    if not fresh or not fresh.active or fresh.registration_pending:return []
    role = db.get(Role, fresh.role, populate_existing=True)
    return sorted(set(role.permissions)&ROLE_LIMITS.get(fresh.role,frozenset())) if role else []

def require(db, user, permission):
    if permission not in permissions(db, user):
        raise HTTPException(403, 'Bạn không có quyền thực hiện thao tác này.')
    if permission in PRIMARY_BUSINESS and user.workspace_id!='primary':
        raise HTTPException(403,'Workspace chưa có nguồn dữ liệu nghiệp vụ riêng.')

def require_global_admin(db,user):
    require(db,user,'settings.manage')
    if user.workspace_id!='primary':raise HTTPException(403,'Không được quản trị cấu hình hệ thống từ workspace khác.')

def workflow_scope(user):
    owners=select(User.id).where(User.workspace_id==user.workspace_id)
    agents=select(Agent.id).where(Agent.workspace_id==user.workspace_id)
    agent_visibility=Workflow.user_id==user.id
    if user.role=='Admin':agent_visibility=True
    elif user.role=='Manager':
        shared=select(Agent.id).where(Agent.workspace_id==user.workspace_id,Agent.visibility=='workspace')
        agent_visibility=or_(Workflow.user_id==user.id,Workflow.agent_id.in_(shared))
    scope=Workflow.user_id.in_(owners) & or_(Workflow.agent_id.is_(None),Workflow.agent_id.in_(agents)&agent_visibility)
    return scope & (Workflow.user_id==user.id) if user.role=='Employee' else scope

def visible(user, owner):
    return user.role in ('Admin', 'Manager') or user.id == owner
