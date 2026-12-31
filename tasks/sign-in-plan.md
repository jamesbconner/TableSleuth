# Sign-in with one password

- **Status:** approved 2026-12-31
- **Goal:** nobody can see or do anything in TableSleuth without the password.
- **Done when:** without it, every address of the API is refused, on a PC as well as behind the load
  balancers of AWS and Azure. Then 1.0.0 can be released.

Decided on 2026-12-31: one shared password, in the settings, with a sign-in page of our own. No accounts
and no roles. HTTPS is required, so that the password never crosses a network readable.

## How it works

1. The password is the setting `TABLESLEUTH_PASSWORD`: in `.env` on a PC, and later from Secrets Manager
   on AWS and Key Vault on Azure. It has at least 12 characters.
2. Without it, Compose stops at once and says what to set. The API also refuses to start by itself,
   because AWS and Azure don't use Compose.
3. Any page shows the sign-in page first, at the same address, so a bookmark still leads to its page.
4. The right password sets a cookie for 30 days. **Sign out**, in the navigation, removes it.
5. Changing the password and restarting signs everyone out.

| Open without signing in | Why |
|---|---|
| The page's own code (HTML, JavaScript, styles) | It is public on GitHub, and holds no data |
| Signing in and out | |
| `/api/health` | Docker, AWS and Azure ask it whether the API works. It currently also tells the version and the state of each service, and will only say whether it works |

Everything else needs the cookie or the API key: all other API addresses, live updates, and the API's
documentation.

## HTTPS is required

| Opened as | What happens |
|---|---|
| `https://` and any allowed name | Works |
| `http://localhost` or `http://127.0.0.1` | Works. The connection never leaves the computer, and browsers treat it as safe too |
| `http://` and any other name | Refused. The page shows no password field and says why, because a refusal by the API would come after the password was sent. The API refuses all requests as well, also those with an API key |

- **There is no setting to turn this off.**
- **Where HTTPS comes from:** only the load balancers of AWS and Azure (M9 and M10). HTTP is only for localhost.
  Other networks aren't supported, so there is no guide for them.
- **How TableSleuth knows:** the proxy says so in `X-Forwarded-Proto`. nginx currently replaces that with
  its own value and will pass it on instead. Someone could forge it, but only for their own connection.
  AWS and Azure both document that they send it, and Azure also redirects HTTP to HTTPS by default. On AWS
  that redirect has to be set up in M9.
- Over HTTPS, browsers are told to never use HTTP for that name again (HSTS). Not for `localhost`, because
  that would also affect Jidou and everything else there.
- **Behind the load balancer** the connection to TableSleuth is normally not encrypted, but inside the
  private network. M9 and M10 decide whether to encrypt that part too.

## Choices

| Choice | Reason |
|---|---|
| **The cookie is signed, not stored** | Sessions in Redis would lock everyone out when Redis is down, also from the Status page that says so. A signed cookie needs no storage and works with several copies of the API. **The price:** signing out only removes the cookie from that browser. A copied cookie works until it expires or the password changes |
| **The signing key is made from the password**, slowly (scrypt, once at the start) | No second secret to set. Slow, so that a copied cookie doesn't help much with guessing the password |
| **Cookie: `HttpOnly`, `SameSite=Strict`, and `Secure` over HTTPS** | Scripts can't read it, and other websites can't use it |
| **10 wrong passwords a minute, for everyone together** | Behind a load balancer, all visitors can seem to have one address, and the header with the real one can be forged. **The price:** someone who keeps guessing can stop new sign-ins meanwhile. Whoever is signed in notices nothing. Each copy of the API counts for itself |
| **The API key is only for programs** | nginx adds it to every request today, which would let everyone past the password. Without a key set, programs can't use the API |
| **No new library** | Python has what is needed, and one password doesn't justify a framework |

## Work

One pull request, because half of it would leave the application open or unusable.

1. [x] **API:** the password setting, the signed cookie, `POST` and `DELETE /api/session`, the limit for
   wrong passwords, one check in front of every route that takes the cookie or the key, the HTTPS rule,
   and the shorter health check
2. [x] **nginx and development server:** no longer add the API key, pass on `X-Forwarded-Proto`, HSTS
3. [x] **Pages:** sign-in page, **Sign out**, and back to the sign-in page when the cookie has expired.
   Signing out also forgets the data that the page has loaded
4. [x] **Setup:** Compose, `.env.example`, `make.py`, the checks at GitHub, and the load and failure tests
5. [x] **Documentation:** quickstart, setup, troubleshooting, architecture, `PRODUCT.md`, changelog, and a
   decision record
6. [x] **Then the release (#121):** bring it up to date, and add the password to its quickstart script

## How it is checked

- A test goes through **every** address the API has, without a cookie, and expects a refusal. So a new
  address can't be forgotten.
- Refused: a changed cookie, an expired one, one from before the password changed, live updates without
  one, and odd spellings of the open addresses.
- The password appears in no log, error message or answer.
- In the real application: signing in and out in a browser, both themes, keyboard only, and the automatic
  accessibility check.
- Behind a second proxy with HTTPS, as a stand-in for AWS and Azure: the cookie is `Secure`, and live
  updates work.
- Opened with `http://` and another name: no password field, and every address of the API refuses.

## Not included

- Certificates. TableSleuth neither creates nor renews them. That stays with the load balancer.
- Accounts, roles, sign-in with Google or a company account, a second factor, and "forgot password": the
  person who runs it can read or change the setting.
- PostgreSQL and Redis on a PC. Their ports are only open to programs on the same computer, as now.

## For your own copy

After this, your `.env` needs a line with `TABLESLEUTH_PASSWORD`, or TableSleuth won't start. You add it
yourself, so I never see the password.

Without that line, Compose refuses every command, also `docker compose down`. In `.env`, a password with
`$` or `#` needs single quotes around it.
