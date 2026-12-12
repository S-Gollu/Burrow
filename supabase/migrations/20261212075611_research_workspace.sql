-- Private application schema. API transactions assume the unprivileged role below.
create extension if not exists vector with schema extensions;
create schema burrow;
create role burrow_api nologin nobypassrls;
grant burrow_api to postgres;
grant usage on schema burrow, extensions to burrow_api;

create table burrow.profiles (
    id uuid primary key references auth.users(id) on delete cascade,
    created_at timestamptz not null default now()
);
create table burrow.sessions (
    id uuid primary key, owner uuid not null references burrow.profiles on delete cascade,
    title text not null, mode text not null, created timestamptz not null, updated timestamptz not null,
    revision integer not null check (revision > 0), share_key text unique
);
create index sessions_owner_updated on burrow.sessions(owner, updated desc);
create table burrow.nodes (
    session_id uuid references burrow.sessions on delete cascade, id text, ordinal integer not null,
    label text not null, explanation text not null, category text not null,
    depth integer not null check (depth between 0 and 3), expanded boolean not null,
    primary key (session_id,id)
);
create table burrow.sources (
    session_id uuid references burrow.sessions on delete cascade, id text,
    title text not null, url text not null, quote text not null, publisher text not null,
    primary key (session_id,id)
);
create table burrow.citations (
    session_id uuid, node_id text, passage_id text, ordinal integer not null,
    primary key(session_id,node_id,passage_id),
    foreign key(session_id,node_id) references burrow.nodes on delete cascade,
    foreign key(session_id,passage_id) references burrow.sources on delete cascade
);
create table burrow.edges (
    session_id uuid, source text, target text, relation text not null, check(source <> target),
    primary key(session_id,source,target),
    foreign key(session_id,source) references burrow.nodes on delete cascade,
    foreign key(session_id,target) references burrow.nodes on delete cascade
);
create table burrow.research_cache (
    owner uuid not null references auth.users on delete cascade, key text not null,
    expires timestamptz not null, passages jsonb not null, primary key(owner,key)
);
create table burrow.embeddings (
    owner uuid not null references auth.users on delete cascade, model text not null, digest text not null,
    embedding extensions.vector(384) not null, primary key(owner,model,digest)
);
create table burrow.usage (
    bucket text, day date not null default (timezone('utc',now())::date),
    operations integer not null check(operations > 0), primary key(bucket,day)
);

grant select, insert, update, delete on all tables in schema burrow to burrow_api;
alter table burrow.profiles enable row level security;
create policy profile_owner on burrow.profiles for all to burrow_api
using(id=current_setting('burrow.owner',true)::uuid) with check(id=current_setting('burrow.owner',true)::uuid);
alter table burrow.sessions enable row level security;
create policy own_session on burrow.sessions for all to burrow_api
using(owner=current_setting('burrow.owner',true)::uuid) with check(owner=current_setting('burrow.owner',true)::uuid);
create policy shared_read on burrow.sessions for select to burrow_api
using(share_key is not null and share_key=current_setting('burrow.share',true));
do $$
declare t text;
begin
    foreach t in array array['nodes','sources','edges','citations'] loop
        execute format('alter table burrow.%I enable row level security',t);
        execute format('create policy read_visible on burrow.%I for select to burrow_api using(exists(select 1 from burrow.sessions s where s.id=session_id))',t);
        execute format('create policy owner_write on burrow.%I for all to burrow_api using(exists(select 1 from burrow.sessions s where s.id=session_id and s.owner=current_setting(''burrow.owner'',true)::uuid)) with check(exists(select 1 from burrow.sessions s where s.id=session_id and s.owner=current_setting(''burrow.owner'',true)::uuid))',t);
    end loop;
    foreach t in array array['research_cache','embeddings'] loop
        execute format('alter table burrow.%I enable row level security',t);
        execute format('create policy owner_only on burrow.%I for all to burrow_api using(owner=current_setting(''burrow.owner'',true)::uuid) with check(owner=current_setting(''burrow.owner'',true)::uuid)',t);
    end loop;
end $$;
alter table burrow.usage enable row level security;
create policy usage_scope on burrow.usage for all to burrow_api
using(bucket in ('global',current_setting('burrow.owner',true)))
with check(bucket in ('global',current_setting('burrow.owner',true)));
