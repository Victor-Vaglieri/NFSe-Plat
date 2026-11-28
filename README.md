# VeVOn NFSe SaaS

**VeVOn NFSe SaaS** é uma plataforma Full-Stack voltada para gestão de notas fiscais de serviço (NFS-e), contratos, Ordens de Serviço (OS), fechamento gerencial mensal em PDF e exportação contábil.

## 1. Visão Geral

* **Para a Empresa:** Controle de contratos, Ordens de Serviço (OS), upload de notas fiscais em PDF com extração/OCR e módulo de **emissão simulada** (assinatura XML RSA-SHA256 com certificado de simulação, sem valor fiscal).
* **Para a Contabilidade:** Relatórios gerenciais mensais em PDF (gráfico vetorial com `reportlab` e fusão de PDFs com `PyMuPDF`) e rota de exportação SPED em texto posicional.

> **Aviso de Escopo Fiscal e Segurança:**
> - **Faturamento/Emissão (`BILLING_MODE=SIMULATION`):** A emissão nativa atual opera exclusivamente em modo de **simulação** (`status="SIMULADA"`, `is_simulated=True`, `fiscal_validity=false`). Notas simuladas são excluídas do faturamento fiscal confirmado e da exportação SPED. O modo `BILLING_MODE=PRODUCTION` permanece bloqueado (`503`) até a integração com provedor municipal e certificado A1 real.
> - **SPED / EFD-Contribuições (Guia Prático v1.35 / `COD_VER=006` / PGE v6.2.0):** Suporte implementado no backend Python exclusivamente para **Lucro Presumido** (`COD_INC_TRIB=2`, `IND_REG_CUM=9`, `IND_ATIV=1` prestador de serviços; sem CPRB/Bloco P e sem instituição financeira/Bloco I) até a competência **`2026-12`**; períodos a partir de `2027-01` são rejeitados com `422` (NT RFB 13/2026). Exige metadados fiscais/contábeis validados via `GET/PUT /api/v1/tenant/fiscal-settings` (`TENANT_ADMIN`) e dados fiscais/participante/data de emissão explícitos nas notas elegíveis via `PATCH /api/v1/invoices/{invoice_id}/fiscal-data` (sem invenção de regras tributárias; notas `SIMULADA` excluídas).

## 2. Arquitetura e Segurança (Backend Python)

* **Banco de Dados Separado & Migrações Alembic:** Dois bancos PostgreSQL em produção (`AUTH_DATABASE_URL` e `APP_DATABASE_URL`), gerenciados exclusivamente via **Alembic** (`alembic/versions_auth` e `alembic/versions_app`). A inicialização da API não executa auto-DDL (`create_all` removido).
* **Autenticação por Cookies HttpOnly + CSRF:** Tokens de acesso curtos (`15 min`) e refresh tokens revogáveis armazenados em cookies `HttpOnly; Secure; SameSite=None` (compatível com Vercel -> Render), lista explícita `CORS_ALLOWED_ORIGINS` (`https://` obrigatório em produção), bootstrap `GET /api/v1/auth/csrf` e proteção CSRF double-submit (`X-CSRF-Token`) em requisições mutáveis.
* **Onboarding Multi-Tenant Seguro:** Cadastro self-service de nova organização exige CNPJ válido (dígitos verificadores) e cria o primeiro usuário como `TENANT_ADMIN` (`is_superuser=False`) em transação atômica. Entrada em organização existente ocorre apenas via convite assinado/expirável emitido por `TENANT_ADMIN`. Em bancos legados migrados via `0002_auth_remediation`, usuários existentes recebem `role='MEMBER'` por princípio do menor privilégio (sem autopromoção); para tenants legados sem `is_superuser=True`, o operador deve promover explicitamente o administrador designado para `TENANT_ADMIN` por procedimento auditado no banco de autenticação antes de emitir convites ou configurar `/api/v1/tenant/fiscal-settings`.
* **Armazenamento Privado de Documentos:** O diretório `UPLOAD_DIR` (em produção, Render Persistent Disk fora da raiz pública) nunca é exposto via `/uploads`. Downloads são servidos exclusivamente por endpoints autenticados com verificação de tenant e cabeçalho `X-Content-Type-Options: nosniff`.
* **Uploads Limitados e Seguros:** Uploads em `POST /api/v1/invoices/upload` validam limite de bytes (`413`), extensão `.pdf`, cabeçalho mágico `%PDF-`, integridade estrutural, limite de páginas e timeout de OCR com limpeza automática em caso de falha.
* **Consultas em SQL & Paginação:** Consultas mensais usam `COALESCE(issue_date, created_at)` com intervalo semiaberto `[início, próximo_mês)` e índices compostos; `GET /api/v1/invoices/` retorna array JSON paginado (`limit` padrão 50, máximo 200) com cabeçalho `X-Total-Count`.

## 3. Stack Tecnológica

* **Frontend (`frontend/`):** Next.js 14 / React, Tailwind CSS, TypeScript.
* **Backend Python (`backend-python/`):** Python 3.12, FastAPI, SQLAlchemy, Alembic, PyMuPDF, ReportLab, pytesseract, lxml, signxml.
* **Backend Java (`backend-java/`):** Java 21, Spring Boot 3, JPA/Hibernate, Apache PDFBox.
* **Banco de Dados:** PostgreSQL em produção (Auth DB + App DB separados); SQLite permitido apenas em desenvolvimento/testes.

## 4. Variáveis de Ambiente (Backend Python)

Configure `backend-python/.env` com base em `backend-python/.env.example` (em produção, ver `render.yaml`):

| Variável | Obrigatória em Produção | Descrição |
| :--- | :---: | :--- |
| `ENVIRONMENT` | Sim | `development`, `test`, `staging` ou `production` |
| `SECRET_KEY` | Sim | Segredo JWT com mínimo de 32 bytes (sem fallback padrão) |
| `AUTH_DATABASE_URL` | Sim | URL PostgreSQL do banco de autenticação (`users`, `tenants`, `tenant_invitations`, sessões) |
| `APP_DATABASE_URL` | Sim | URL PostgreSQL do banco de aplicação (`contracts`, `service_orders`, `invoices`, `reports`) |
| `UPLOAD_DIR` | Sim | Diretório persistente fora da raiz web (ex.: `/var/data/nfse/uploads` no Render Persistent Disk) |
| `CORS_ALLOWED_ORIGINS` | Sim | Lista explícita de origens permitidas (ex.: `https://app.vercel.app`; sem `*`) |
| `COOKIE_SECURE` | Sim (`true`) | Flag `Secure` nos cookies de sessão |
| `COOKIE_SAMESITE` | Sim (`none`) | Política `SameSite` (`none` para topologia cross-site Vercel/Render) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Não (`15`) | TTL do access token em minutos |
| `REFRESH_TOKEN_EXPIRE_DAYS` | Não (`7`) | TTL do refresh token revogável em dias |
| `BILLING_MODE` | Sim (`SIMULATION`) | `SIMULATION` (ativo) ou `PRODUCTION` (bloqueado com `503`) |
| `SIGNING_KEY_PATH` / `SIGNING_CERT_PATH` | Não | Caminhos da chave/certificado para assinatura XML em modo simulação |
| `MAX_UPLOAD_BYTES` / `MAX_PDF_PAGES` / `OCR_TIMEOUT_SECONDS` | Não | Limites de proteção para uploads e OCR |

## 5. Migrações, Execução e Testes (Python)

```bash
cd backend-python
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt

# Aplicar migrações Alembic nos dois bancos (Auth e App)
alembic -c alembic.ini -x target=auth upgrade head
alembic -c alembic.ini -x target=app upgrade head

# Executar API
uvicorn app.main:app --host 0.0.0.0 --port 8000

# Executar suíte automatizada de testes e linter (pyproject.toml exclui apenas arquivos legados intocados fora do escopo)
pytest -v --cov=app --cov-report=term-missing
ruff check app tests alembic
```

### Frontend e Backend Java

1. **Frontend (Next.js):**
   ```bash
   cd frontend
   npm run dev
   ```
2. **Backend Java (`backend-java/`):**
   * **Governança de Schema (Alembic-First):** O Alembic em `backend-python/` (`alembic -c alembic.ini -x target=auth upgrade head` e `-x target=app upgrade head`) é a única autoridade de schema para ambos os bancos (Auth e App). O runtime Java executa Hibernate com `ddl-auto: none` (zero auto-DDL em runtime).
   * **Variáveis de Ambiente e Precedência (Fail-Fast em Conflito):** O backend Java aceita seus nomes primários e os aliases compatíveis com Python/Render; se ambos forem definidos com valores efetivos diferentes, a inicialização falha imediatamente:
     - `ENVIRONMENT`: `development`, `test`, `staging` ou `production` (padrão `development`).
     - `DB_AUTH_URL` / `AUTH_DATABASE_URL` e `DB_APP_URL` / `APP_DATABASE_URL`: aceitam `jdbc:postgresql://`, `postgres://`, `postgresql://` (e `jdbc:sqlite:` / `sqlite:///` apenas fora de produção). Em `ENVIRONMENT=production`, exige PostgreSQL explícito nos dois bancos (rejeita SQLite e o legado `DATABASE_URL` único).
     - `JWT_SECRET` / `SECRET_KEY` (obrigatório, >= 32 bytes UTF-8, sem fallback padrão) e `PREVIOUS_JWT_SECRET` / `PREVIOUS_SECRET_KEY` (rotação opcional); `JWT_EXPIRATION_MS` / `ACCESS_TOKEN_EXPIRE_MINUTES` (padrão `900000` ms / `15` min). Mantém autenticação Bearer (`Authorization: Bearer <jwt>` com `sub=user_id`).
     - `UPLOAD_DIR`: em `ENVIRONMENT=production`, é obrigatório informar um caminho **absoluto** fora de qualquer raiz web/pública/estática (`public`, `static`, `webapp`, `wwwroot`, `htdocs`, `www`, `META-INF/resources`, `frontend/public` ou `spring.web.resources.static-locations`); o deploy em produção **deve montar um volume persistente** (ex.: Render Persistent Disk em `/var/data/nfse/uploads`) — contrato operacional de infraestrutura, pois a persistência do volume entre reinícios de contêiner não é verificável apenas pelo filesystem local. Em dev/test o padrão é `../uploads`. Limites: `MAX_UPLOAD_BYTES` (`10485760`), `MAX_PDF_PAGES` (`20`), `OCR_TIMEOUT_SECONDS` (`30`). Uploads de NFS-e aceitam somente PDF com extração de texto via PDFBox (sem OCR); anexos de OS aceitam PDF, PNG e JPG.
     - **SPED / EFD-Contribuições:** Paridade com o contrato Lucro Presumido (`COD_VER=006`, até `2026-12`, exclusão de `SIMULADA`, `GET/PUT /api/v1/tenant/fiscal-settings` para `TENANT_ADMIN` e `PATCH /api/v1/invoices/{invoice_id}/fiscal-data`).
   * **Execução e Testes:**
     ```bash
     cd backend-java
     # Garanta migrações Alembic aplicadas previamente em Auth e App DB
     ./mvnw test            # Windows: .\mvnw.cmd test
     ./mvnw spring-boot:run
     ```
