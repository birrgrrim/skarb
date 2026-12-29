# Deployment

Skarb runs on a Mac as a launchd daemon under a service user without a login, behind Caddy. The scripts are in `deploy/`.

```
/Users/services/skarb/
├── current -> releases/<name>
├── releases/       # code, built UI and a Python environment for each release
├── data/           # database, backups, public backup key; service user only
├── offsite/        # encrypted backups, waiting to be copied away
├── python/         # Python managed by uv
└── logs/
```

## Requirements

- A user `services` in the group `staff`
- `uv` and `caddy` from Homebrew
- A local DNS name that points to the server
- SSH access as an administrator

## First installation

1. **Install the application.** On the development machine, with everything committed:

   ```bash
   make deploy HOST=server
   ```

2. **Bring the existing data**, if there is any. Stop entering data on the development machine first, and let it make a backup.

   ```bash
   scp data/backups/<newest>.db server:/tmp/skarb-import.db
   ```

   Then on the server, where `skarb` stands for running a command as the service user:

   ```bash
   skarb() { (cd /Users/services/skarb/current/backend && sudo -u services env SKARB_DATA_DIR=/Users/services/skarb/data .venv/bin/python -m "$@"); }

   sudo launchctl bootout system/com.skarb.server
   sudo chown services /tmp/skarb-import.db
   skarb skarb.restore /tmp/skarb-import.db
   sudo rm /tmp/skarb-import.db
   sudo launchctl bootstrap system /Library/LaunchDaemons/com.skarb.server.plist
   ```

   The login password comes along. Without data to bring, set one with `skarb skarb.password`.

3. **Create the backup key.** Save the secret key in a password manager. It is shown once, and without it the off-site copies are useless.

   ```bash
   skarb skarb.backup_key
   ```

4. **Copy backups away.** As the user who owns the synced folder, without sudo. The default is iCloud Drive.

   ```bash
   /Users/services/skarb/current/deploy/install-offsite.sh
   ```

   macOS may ask to let `bash` use iCloud Drive. This works only while that user is logged in on the screen of the server; locking the screen is fine.

5. **Set up Caddy.** The second argument is the launchd label of a Caddy that already runs. Its sites move to the new shared one. The old daemon comes back if any of them starts to answer differently.

   ```bash
   sudo /Users/services/skarb/current/deploy/install-caddy.sh skarb.example [OLD_LABEL]
   ```

6. **Trust the certificate.** Copy `/Users/services/caddy/root.crt` to every device and trust it. On iOS, install the profile, then turn it on in Settings → General → About → Certificate Trust Settings.

To add another site later, put a file into `/Users/services/caddy/sites/` and restart `com.services.caddy`.

## Updating

```bash
make deploy HOST=server
```

The script makes a backup first. If the new release does not become healthy within a minute, the script goes back to the previous one. If the release had already changed the schema, it also restores the backup made just before that.

## Going back by hand

```bash
cd /Users/services/skarb/current
sudo deploy/rollback.sh                    # what is installed
sudo deploy/rollback.sh RELEASE [BACKUP]
```

An older release cannot open a newer schema. The revision is in the name of each backup: `skarb-<version>-<revision>-<time>.db`.

## Backups

- Once a day after 3:00 Kyiv time, and at startup if a day was missed. Also before every migration.
- Everything from the last 30 days is kept, then the first backup of each month.
- The newest one is encrypted with [age](https://age-encryption.org) for the public key and copied away.
- The UI shows the age of both, and warns when either is older than 48 hours.

### Restoring

Stop the server, run `skarb skarb.restore FILE` as in step 2, start it again. For an `.age` file it asks for the secret key. The data being replaced is backed up first.

The files are ordinary `age` files, so `age -d -i key.txt FILE` opens them without Skarb.
