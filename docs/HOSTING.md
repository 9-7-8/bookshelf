# Hosting it somewhere other than your own computer

The library is meant to run on a computer you own, reached over [Tailscale](https://tailscale.com). If you'd rather
not keep a machine switched on, you can run the same thing in the cloud. This guide covers that, step by step, and
puts **privacy first**: the aim in every case is that **you are the only person who can reach it**.

Nothing here creates an account or deploys anything for you. The names below (`my-bookshelf`,
`example-machine.example-tailnet.ts.net`) are placeholders: use your own.

---

## Read this first: the privacy rules for any hosted copy

1. **Tailscale-only access is the recommended way.** The container joins your tailnet and is reachable only from
   your own devices. It gets **no public address**. Tailscale **Funnel** (which puts a service on the public
   internet) is **never** used by this project, and you shouldn't turn it on.
2. **If a public URL is unavoidable**, put all of these in front of it:
   - the provider's own sign-in in front of the app (Microsoft Entra ID "Easy Auth", Google IAP, or Cloudflare
     Access), limited to **your own account**;
   - a strong password in the app too (`BOOKSHELF_PASSWORD`, at least 16 characters; it's stored hashed);
   - HTTPS only (every provider below does this for you);
   - the app's own rules stay on: editing, uploading and settings are owner-only, and it never lists folders.
   When the app listens beyond 127.0.0.1 (`HOST=0.0.0.0`), anyone who isn't on the same machine **must** give the
   password; Tailscale identity headers are ignored from anywhere but 127.0.0.1.
3. **Storage stays private.** Never make the storage account, bucket or volume public, and never turn on "public
   blob access" or static-website hosting for it.
4. **Your books are your responsibility.** Copyrighted books on cloud storage must stay private to you: don't
   share the URL, the storage, or logins.
5. **Back up the volume.** Everything (settings, catalogue, books, covers) lives in one folder, `/data`. Snapshot or
   copy it regularly (each section says how).
6. **What the provider can see.** The host can technically read anything stored on its disks and the traffic that
   reaches your container. Tailscale traffic is end-to-end encrypted between your devices and the container, but
   your files at rest are on the provider's storage. If that matters to you, self-host.
7. **Costs.** The app is tiny (it idles at a few tens of MB of memory). What costs money is mostly **storage**, and
   that grows with your library. Free tiers change: check the provider's current pricing page before relying on one.
8. **Check that only you can reach it.** After setting up, take a phone, turn off Tailscale (or Wi-Fi + Tailscale)
   and try the URL. It should **fail to load**. Then turn Tailscale back on and it should load. If it loads with
   Tailscale off, stop and fix it before uploading anything.

### Tailscale in a container: auth keys

The container joins your tailnet with an **auth key** you make in the Tailscale admin console (Settings → Keys).

- **Never put the key in the image, the Dockerfile, a compose file or git.** Give it at run time as a secret
  (`TS_AUTHKEY`). The start script unsets it once Tailscale is up.
- **Reusable**: leave off. One key, one container.
- **Ephemeral**: on means the machine disappears from your tailnet when the container stops, and comes back with a
  new name. For a server with a stable address, leave it **off** and keep Tailscale's state on the volume
  (`TS_STATE_DIR=/data/tailscale`), so the container keeps its identity across restarts.
- **Tags** (e.g. `tag:bookshelf`): a tagged machine belongs to the tailnet, not to you, and your ACLs can decide
  exactly who reaches it. Note: Tailscale serve adds no user headers for requests *from* tagged devices, so the app
  treats those as anonymous (allowed to read only in "Anyone on my tailnet" mode).
- Expiring keys: the key is only used to join. Once joined, the machine stays joined (disable key expiry for that
  machine in the admin console if you don't want to re-authenticate every 180 days).

Two ways to run Tailscale next to the app, both in `deploy/`:

| | File | Use when |
|---|---|---|
| **Sidecar** (official `tailscale/tailscale` image, userspace networking, `TS_SERVE_CONFIG`) | `docker-compose.tailscale.yml`, `azure-containerapp.yaml`, `tailscale-serve.json` | the host runs two containers side by side sharing a network (Docker, Azure Container Apps, Kubernetes) |
| **All in one** (`tailscaled` inside the app's image) | `Dockerfile.tailscale`, `start-with-tailscale.sh`, `fly.toml` | the host runs one container (Fly.io, Cloud Run) |

In both, the app listens on `127.0.0.1:8150` and `tailscale serve` proxies `https://my-bookshelf.<your-tailnet>.ts.net`
to it.

### Settings from the environment

Any setting can be given as `BOOKSHELF_<NAME>` (see `bookshelf/settings.py`), for example
`BOOKSHELF_SITE_TITLE=Books`, `BOOKSHELF_ACCESS_MODE=owner`, `BOOKSHELF_OWNER_LOGIN=you@example.com`,
`BOOKSHELF_ALLOWED_HOSTS=books.example.com`, `BOOKSHELF_MAX_UPLOAD_MB=200`. `BOOKSHELF_PASSWORD` sets the password
(stored hashed). `BOOKSHELF_DATA` is the volume path (default `/data` in the image). `HOST` and `PORT` choose where it
listens. Values from the environment win over the Settings page.

---

## Azure Container Apps (recommended cloud path: Tailscale sidecar)

What you get: a container with no public address, its library on an Azure Files share, reachable from your tailnet.

1. Install the Azure CLI and sign in: `az login`.
2. Create a resource group and a Container Apps environment:
   ```
   az group create --name my-bookshelf-rg --location eastus
   az containerapp env create --name my-bookshelf-env --resource-group my-bookshelf-rg --location eastus
   ```
3. Create a **private** storage account and a file share (leave "Allow Blob anonymous access" **off**):
   ```
   az storage account create --name mybookshelfstore --resource-group my-bookshelf-rg --sku Standard_LRS --allow-blob-public-access false --min-tls-version TLS1_2
   az storage share-rm create --storage-account mybookshelfstore --name library --quota 20
   ```
   Then add it to the environment (`az containerapp env storage set ... --azure-file-account-name mybookshelfstore --azure-file-share-name library --access-mode ReadWrite`).
   Copy `deploy/tailscale-serve.json` into the share's root (the sidecar reads it from `/data`).
4. Build and push the image to a registry you control (Azure Container Registry is simplest):
   `az acr build --registry <your-registry> --image my-bookshelf:latest .`
5. Make a Tailscale auth key (see above). Fill in the `<...>` values in `deploy/azure-containerapp.yaml`, then create
   the app and its secret:
   ```
   az containerapp create --resource-group my-bookshelf-rg --name my-bookshelf --yaml deploy/azure-containerapp.yaml
   az containerapp secret set --resource-group my-bookshelf-rg --name my-bookshelf --secrets ts-authkey=<your key>
   ```
6. Open `https://my-bookshelf.<your-tailnet>.ts.net/` on a device in your tailnet. The first login to visit becomes
   the owner (or set `BOOKSHELF_OWNER_LOGIN`). Do the phone check from "Read this first".

Keep `minReplicas` and `maxReplicas` at 1: the catalogue is one SQLite file on one share. SQLite over a network
share is fine for one person but don't run two copies against it.

**Backups:** turn on Azure Files share snapshots (or Azure Backup for the share).
**Cost:** Container Apps has a monthly free grant of compute; a replica that's always on may exceed it. Azure Files
is billed by size. Check the current pricing page.

### Azure with a public URL instead (only if you can't use Tailscale)

1. In the YAML, set `ingress: { external: true, targetPort: 8150 }` and add `HOST=0.0.0.0`,
   `BOOKSHELF_ALLOWED_HOSTS=<your app's hostname>` and a `BOOKSHELF_PASSWORD` secret to the bookshelf container.
   Drop the tailscale container.
2. Turn on **Authentication** (Easy Auth) in the portal: Identity provider **Microsoft**, "Require authentication",
   "HTTP 302 redirect", and in the Entra app registration restrict sign-in to **your own account** (Enterprise
   applications → the app → Properties → "Assignment required" = Yes, then assign only yourself).
3. You now sign in twice: once with Microsoft, once with the app's password. That's on purpose.

---

## Fly.io (Tailscale inside the container)

1. Install `flyctl` and sign in.
2. From the repository root:
   ```
   fly launch --no-deploy --copy-config --config deploy/fly.toml
   fly volumes create bookshelf_data --size 3
   fly secrets set TS_AUTHKEY=<your key>
   fly deploy --config deploy/fly.toml
   ```
3. `deploy/fly.toml` has **no `[http_service]` section**, so Fly gives the app no public address. Don't add one.
   Also run `fly ips list` after deploying: if any public IP is listed, release it (`fly ips release <ip>`).
4. Open `https://my-bookshelf.<your-tailnet>.ts.net/` and do the phone check.

**Backups:** Fly snapshots volumes daily (kept a few days); also copy `/data` out now and then with `fly ssh sftp`.
**Cost:** a small machine plus a few GB of volume; check Fly's pricing page.

---

## Google Cloud Run

Cloud Run is built for public HTTP services that sleep when idle, which suits this app less well: a sleeping
container drops off your tailnet, and Cloud Run's disk is temporary unless you mount a bucket or Filestore.

- **With Tailscale:** build `deploy/Dockerfile.tailscale`, deploy with `--no-allow-unauthenticated`,
  `--min-instances=1 --max-instances=1`, `--ingress=internal` (so nothing public reaches it), the auth key from
  Secret Manager as `TS_AUTHKEY`, and a Cloud Storage volume mount (gcsfuse) or Filestore at `/data`. Cloud Run's
  second-generation execution environment is needed for userspace Tailscale. The bucket must have
  "Public access prevention" **enforced**.
- **With IAP (no Tailscale):** put Identity-Aware Proxy in front (via a load balancer), allow only your Google
  account, set `HOST=0.0.0.0`, `BOOKSHELF_ALLOWED_HOSTS=<your hostname>` and a `BOOKSHELF_PASSWORD`.

**Backups:** turn on object versioning for the bucket. **Cost:** with `min-instances=1` you pay for an always-on
instance; storage by size.

---

## A small always-free or cheap VM (Oracle Cloud free tier, or any VPS)

This is the closest thing to self-hosting, and the simplest:

1. Make the VM (Oracle's Always Free Ampere A1, or a small VPS). In its firewall / security list, **don't open any
   inbound port** except SSH (and you can close SSH too once Tailscale SSH works).
2. Install Docker and Docker Compose, clone this repository.
3. Put your auth key in `deploy/.env` as `TS_AUTHKEY=...` (this file is never committed).
4. `docker compose -f deploy/docker-compose.tailscale.yml up -d`
5. Open `https://my-bookshelf.<your-tailnet>.ts.net/` and do the phone check.

You can also skip Docker: install Python and Tailscale on the VM, `python app.py --tailscale-serve`, and run it as a
service (systemd). **Backups:** copy the `library` volume (or `./data`) somewhere else on a schedule (restic, or the
provider's disk snapshots). **Cost:** Oracle's free tier is free but can be reclaimed if idle; a VPS is a few
dollars a month.

---

## Other ideas, with honest trade-offs

| Option | Good | Less good |
|---|---|---|
| **NAS (Synology Container Manager, Unraid Docker)** | Always on anyway, lots of storage, the compose file works as is | Setup varies by NAS; keep the NAS itself off the public internet |
| **Raspberry Pi** | Cheap, quiet, low power; Python and Tailscale run fine | SD cards wear out: put the library on a USB SSD and back it up |
| **Home Assistant add-on style** | If you run Home Assistant OS, an add-on wrapper of the Dockerfile fits in | Not provided here; you'd write the add-on config yourself |
| **An old laptop or mini PC** | Free if you have one | It has to stay on and awake |
| **Static hosts (GitHub Pages, Netlify, Cloudflare Pages)** | Free | **Can't work**: uploads, edits, the catalogue and the player's place all need a server that writes files. A static site could only show a read-only export |

---

## Quick checklist

- [ ] No public address (or, if public: provider sign-in limited to you + app password + HTTPS).
- [ ] Funnel off.
- [ ] Auth key given as a secret, not in any file.
- [ ] Storage private, no public blob/bucket access.
- [ ] One replica only.
- [ ] Backups of `/data` scheduled.
- [ ] Phone test off the tailnet fails; on the tailnet works.
