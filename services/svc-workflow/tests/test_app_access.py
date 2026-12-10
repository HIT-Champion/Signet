# Copyright 2026 Signet Team
# SPDX-License-Identifier: Apache-2.0
"""Kiểm biên cấp tài khoản, quyền thu hồi và nhóm ứng viên riêng."""
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx2
from fastapi import FastAPI

from svc_workflow.accounts import NewAccount, install
from svc_workflow.app_access import approvers, group, literal, rights
from svc_workflow.flowable import FlowableClient
from svc_workflow.hasura import Actor

TENANT = uuid.UUID(int=1)


class AccessTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_approvers_and_legacy_are_distinct(self):
        hasura = SimpleNamespace(read_sql=AsyncMock(return_value=[['["warehouse"]']]))
        self.assertEqual(await approvers(hasura,TENANT,'phieu_kho',1),{'warehouse'})
        hasura.read_sql.return_value = [['[]']]
        self.assertEqual(await approvers(hasura,TENANT,'phieu_kho',1),set())
        hasura.read_sql.return_value = [['NULL']]
        self.assertIsNone(await approvers(hasura,TENANT,'phieu_kho',1))
        self.assertEqual(literal("O'Connor"),"'O''Connor'")

    async def test_rights_do_not_cache_revoked_members(self):
        hasura = SimpleNamespace(read_sql=AsyncMock(side_effect=[[["{\"phieu_kho\":{\"steps\":[1]}}"]],[["{\"phieu_kho\":{\"steps\":[]}}"]]]))
        actor=Actor('warehouse',TENANT,'staff',None)
        self.assertEqual((await rights(hasura,actor))['phieu_kho']['steps'],[1])
        self.assertEqual((await rights(hasura,actor))['phieu_kho']['steps'],[])

    async def test_replace_broad_role_group_with_app_group(self):
        flow=FlowableClient.__new__(FlowableClient)
        flow._request=AsyncMock(return_value=[{'group':f't:{TENANT}:manager','type':'candidate'}])
        g=group(TENANT,'a_very_long_warehouse_table_name',1)
        await flow.replace_candidate_groups('task-1',[g])
        calls=flow._request.call_args_list
        self.assertEqual(calls[1].args[0],'POST')
        self.assertEqual(calls[1].kwargs['json'],{'group':g,'type':'candidate'})
        self.assertEqual(calls[2].args[0],'DELETE')
        self.assertIn('%3A',calls[2].args[1])

    async def test_account_creation_authorizes_admin_and_stamps_own_tenant(self):
        class Verifier:
            def verify(self,token,app):
                assert app=='office'
                return SimpleNamespace(role='staff' if token=='staff' else 'tenant_admin',tenant_id=TENANT)
        directory=SimpleNamespace(realm='moc',_token=AsyncMock(return_value='internal'),
            _http=SimpleNamespace(post=AsyncMock(return_value=SimpleNamespace(status_code=201))),
            sync_once=AsyncMock(return_value=1),fetch_users=AsyncMock(return_value=[]))
        app=FastAPI();install(app,directory,Verifier())
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app),base_url='http://test') as client:
            self.assertEqual((await client.get('/api/workflow/admin/accounts')).status_code,401)
            temporary = f"Test-{uuid.uuid4().hex}-9"
            body={'username':'warehouse','full_name':'Trưởng kho','password':temporary,'role':'staff','tenant_id':'foreign'}
            denied=await client.post('/api/workflow/admin/accounts',headers={'Authorization':'Bearer staff'},json=body)
            self.assertEqual(denied.status_code,403)
            directory._http.post.assert_not_called()
            created=await client.post('/api/workflow/admin/accounts',headers={'Authorization':'Bearer admin'},json=body)
            self.assertEqual(created.status_code,201)
            sent=directory._http.post.call_args.kwargs['json']
            self.assertEqual(sent['attributes']['tenant_id'],[str(TENANT)])
            self.assertTrue(sent['credentials'][0]['temporary'])
            self.assertNotIn(temporary,created.text)
            self.assertNotIn(temporary,repr(NewAccount(**body)))
