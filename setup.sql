-- Supabase SQL Editor에서 통째로 실행 (여러 번 실행해도 안전)
create extension if not exists pgcrypto;

create table if not exists words(no int primary key, word text not null, meaning text, definition text, example text);
alter table words enable row level security;
drop policy if exists "words read" on words;
create policy "words read" on words for select to authenticated using (true);

-- 학생/관리자 프로필 (로그인 아이디 = username, 내부적으로 username@student.local 사용)
create table if not exists profiles(id uuid primary key references auth.users on delete cascade, username text unique not null, name text not null, is_admin boolean not null default false);
alter table profiles enable row level security;
create or replace function is_admin() returns boolean language sql security definer stable set search_path=public as
$$ select coalesce((select is_admin from profiles where id=auth.uid()),false) $$;
drop policy if exists "own profile" on profiles;
create policy "own profile" on profiles for select to authenticated using (id=auth.uid());
drop policy if exists "admin profiles" on profiles;
create policy "admin profiles" on profiles for select to authenticated using (is_admin());

-- 학습 진행 (학생당 1행) / 퀴즈 결과
create table if not exists progress(user_id uuid primary key references auth.users on delete cascade, day int, pos int, updated_at timestamptz default now());
alter table progress enable row level security;
drop policy if exists "pg own" on progress;
create policy "pg own" on progress for all to authenticated using (user_id=auth.uid()) with check (user_id=auth.uid());
drop policy if exists "pg admin" on progress;
create policy "pg admin" on progress for select to authenticated using (is_admin());

create table if not exists quiz_results(id bigserial primary key, user_id uuid default auth.uid() references auth.users on delete cascade, day int, score int, created_at timestamptz default now());
alter table quiz_results enable row level security;
drop policy if exists "qr insert" on quiz_results;
create policy "qr insert" on quiz_results for insert to authenticated with check (user_id=auth.uid());
drop policy if exists "qr read" on quiz_results;
create policy "qr read" on quiz_results for select to authenticated using (user_id=auth.uid());
drop policy if exists "qr admin" on quiz_results;
create policy "qr admin" on quiz_results for select to authenticated using (is_admin());

-- 계정 생성 (내부용: 앱에서 직접 호출 불가)
create or replace function _make_user(p_username text, p_password text, p_name text, p_admin boolean) returns uuid
language plpgsql security definer set search_path=public,auth,extensions as $$
declare uid uuid := gen_random_uuid(); em text := lower(p_username)||'@student.local';
begin
  insert into auth.users(instance_id,id,aud,role,email,encrypted_password,email_confirmed_at,raw_app_meta_data,raw_user_meta_data,created_at,updated_at,confirmation_token,recovery_token,email_change,email_change_token_new)
  values('00000000-0000-0000-0000-000000000000',uid,'authenticated','authenticated',em,crypt(p_password,gen_salt('bf')),now(),'{"provider":"email","providers":["email"]}','{}',now(),now(),'','','','');
  insert into auth.identities(id,user_id,identity_data,provider,provider_id,last_sign_in_at,created_at,updated_at)
  values(gen_random_uuid(),uid,jsonb_build_object('sub',uid::text,'email',em),'email',uid::text,now(),now(),now());
  insert into profiles(id,username,name,is_admin) values(uid,lower(p_username),p_name,p_admin);
  return uid;
end $$;
revoke all on function _make_user(text,text,text,boolean) from public, anon, authenticated;

-- 관리자 화면에서 호출하는 함수 (관리자만 실행 가능)
create or replace function admin_create_student(p_username text, p_password text, p_name text) returns uuid
language plpgsql security definer set search_path=public as $$
begin
  if not is_admin() then raise exception '관리자만 사용할 수 있습니다'; end if;
  if p_username !~ '^[a-z0-9_]{3,20}$' then raise exception '아이디는 영문 소문자·숫자·_ 3~20자'; end if;
  return _make_user(p_username,p_password,p_name,false);
end $$;
create or replace function admin_reset_password(p_username text, p_password text) returns void
language plpgsql security definer set search_path=public,auth,extensions as $$
begin
  if not is_admin() then raise exception '관리자만 사용할 수 있습니다'; end if;
  update auth.users set encrypted_password=crypt(p_password,gen_salt('bf')), updated_at=now()
   where id=(select id from profiles where username=lower(p_username) and not is_admin);
end $$;
create or replace function admin_delete_student(p_username text) returns void
language plpgsql security definer set search_path=public,auth as $$
begin
  if not is_admin() then raise exception '관리자만 사용할 수 있습니다'; end if;
  delete from auth.users where id=(select id from profiles where username=lower(p_username) and not is_admin);
end $$;
revoke all on function admin_create_student(text,text,text), admin_reset_password(text,text), admin_delete_student(text) from public, anon;
grant execute on function admin_create_student(text,text,text), admin_reset_password(text,text), admin_delete_student(text) to authenticated;

-- API(로그인한 사용자)가 테이블을 쓸 수 있도록 권한 부여
grant select on words, profiles to authenticated;
grant select, insert, update on progress to authenticated;
grant select, insert on quiz_results to authenticated;
grant usage on sequence quiz_results_id_seq to authenticated;

-- 이미지/음성용 공개 버킷
insert into storage.buckets(id,name,public) values('media','media',true) on conflict do nothing;

-- ★ 최초 관리자 계정 (아이디 admin, 비밀번호는 꼭 바꿔서 실행! 1회만)
-- select _make_user('admin','여기에_비밀번호','관리자',true);
