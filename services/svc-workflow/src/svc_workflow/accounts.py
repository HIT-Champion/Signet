# Copyright 2026 Signet Team
# SPDX-License-Identifier: Apache-2.0
"""Quản trị đơn vị cấp tài khoản, Keycloak là nguồn danh tính."""
import re
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .apps.auth import AuthError, TokenVerifier
from .directory import Directory, DirectoryError, to_row


class NewAccount(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r'^[a-z][a-z0-9._-]+$')
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=12, max_length=128, repr=False)
    role: str = 'staff'


def install(app: FastAPI, directory: Directory, verifier: TokenVerifier | None) -> None:
    bearer = HTTPBearer(auto_error=False)

    def admin(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        if creds is None or verifier is None:
            raise HTTPException(401, 'Cần đăng nhập')
        try:
            actor = verifier.verify(creds.credentials, 'office')
        except AuthError as exc:
            raise HTTPException(exc.status, exc.message) from exc
        if actor.role != 'tenant_admin':
            raise HTTPException(403, 'Chỉ quản trị đơn vị cấp tài khoản')
        return actor

    @app.get('/api/workflow/admin/accounts')
    async def accounts(actor=Depends(admin)):
        try:
            users = await directory.fetch_users()
        except DirectoryError as exc:
            raise HTTPException(503, 'Chưa đọc được danh bạ') from exc
        return [row for user in users if (mapped := to_row(user)) and mapped[0] == actor.tenant_id
                for row in [mapped[1]]]

    @app.post('/api/workflow/admin/accounts', status_code=201)
    async def create_account(data: NewAccount, actor=Depends(admin)):
        if data.role not in {'staff','clerk','manager','director','tenant_admin'}:
            raise HTTPException(422, 'Vai trò không hợp lệ')
        if not re.search('[a-zA-Z]', data.password) or not re.search('[0-9]', data.password):
            raise HTTPException(422, 'Mật khẩu cần có chữ và số, tối thiểu 12 ký tự')
        try:
            token = await directory._token()
            response = await directory._http.post(f'/admin/realms/{directory.realm}/users',
                headers={'Authorization': f'Bearer {token}'}, json={
                    'username': data.username, 'firstName': data.full_name.strip(), 'enabled': True,
                    'attributes': {'tenant_id': [str(actor.tenant_id)], 'moc_role': [data.role]},
                    'credentials': [{'type': 'password', 'value': data.password, 'temporary': True}],
                })
            if response.status_code == 409:
                raise HTTPException(409, 'Tên đăng nhập đã được sử dụng')
            if response.status_code != 201:
                raise HTTPException(503, 'Chưa cấp được tài khoản. Kiểm tra cấu hình quản trị Keycloak.')
            # Nếu đồng bộ lỗi, tài khoản đã tồn tại: báo riêng, không báo tạo thất bại để tránh gửi trùng.
            synced = True
            try:
                await directory.sync_once()
            except Exception:
                synced = False
            return {'username': data.username, 'created': True, 'synced': synced, 'temporary_password': True}
        except DirectoryError as exc:
            raise HTTPException(503, 'Chưa kết nối được máy chủ danh tính') from exc
