-- Copyright 2026 Signet Team
-- SPDX-License-Identifier: Apache-2.0
create table kho.members(tenant_id uuid not null,user_id text not null,can_write boolean not null default false,primary key(tenant_id,user_id));
create table kho.products(id bigint generated always as identity primary key,tenant_id uuid not null,sku varchar(40) not null,name varchar(160) not null,unit varchar(30) not null,stock bigint not null default 0 check(stock>=0),unique(tenant_id,sku),unique(tenant_id,id));
create table kho.movements(id bigint generated always as identity primary key,tenant_id uuid not null,product_id bigint not null,kind text not null check(kind in ('nhap','xuat')),quantity integer not null check(quantity>0),note varchar(500),created_by text not null,created_at timestamptz not null default now(),foreign key(tenant_id,product_id) references kho.products(tenant_id,id));
create function kho.post_movement() returns trigger language plpgsql set search_path=pg_catalog,pg_temp as $$
declare delta bigint;
begin
 delta := case when new.kind='nhap' then new.quantity::bigint else -new.quantity::bigint end;
 update kho.products set stock=stock+delta where tenant_id=new.tenant_id and id=new.product_id and stock+delta>=0;
 if not found then raise exception 'Không đủ tồn kho hoặc hàng hóa không thuộc kho của đơn vị'; end if;
 return new;
end $$;
create trigger movement_post before insert on kho.movements for each row execute function kho.post_movement();
