-- Copyright 2026 Signet Team
-- SPDX-License-Identifier: Apache-2.0
-- Trình sinh phục vụ mở rộng Office; module độc lập cài bằng manifest.
alter table sinh_khung.app_access add column parent_app text not null default 'office'
 check(parent_app in ('office','standalone'));

create or replace function sinh_khung.app_right(t uuid, b text, u text, r text) returns jsonb
language sql stable security definer set search_path = pg_catalog, pg_temp as $$
 select jsonb_build_object('scoped', a.tenant_id is not null,
   'parent_app', coalesce(a.parent_app,'office'),
   'read', a.tenant_id is null or r = 'tenant_admin' or m.user_id is not null,
   'write', a.tenant_id is null or r = 'tenant_admin' or coalesce(m.ghi,false),
   'steps', coalesce(to_jsonb(m.buoc), '[]'::jsonb))
 from (select 1) x left join sinh_khung.app_access a on a.tenant_id=t and a.bang=b
 left join sinh_khung.app_member m on m.tenant_id=t and m.bang=b and m.user_id=u
 and exists(select 1 from core.users z where z.id=u and z.tenant_id=t and z.enabled)
$$;
notify pgrst,'reload schema';
