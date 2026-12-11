# Local database and going live on AWS

Tasks S4, E1, E2, E3 and E4. Every command is for **Windows PowerShell**. Lines like `<this>` are values you fill in.

We decided on **PostgreSQL** on both laptops and AWS (A4 used it, and CI already runs on it), with **Python 3.13** and **Django 6.1.3**. Elastic Beanstalk has a Python 3.13 platform on Amazon Linux 2023.

---

## S4. The same database on your laptop

1. Install PostgreSQL for Windows from postgresql.org (the EnterpriseDB installer). Keep port 5432 and remember the password you give the `postgres` user.
2. Make the database:

   ```powershell
   & "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U postgres -c "CREATE DATABASE lostfound;"
   ```

   (Change `17` to the version you installed.)
3. In the project folder:

   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   Copy-Item .env.example .env
   notepad .env      # set SECRET_KEY and the password in DATABASE_URL
   python manage.py migrate
   python manage.py import_campus
   python manage.py load_demo_data --password <pick a password>
   python manage.py runserver
   ```

   If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

---

## Before AWS: the tools and a spending limit

```powershell
winget install Amazon.AWSCLI
pip install awsebcli
aws configure          # your access key, secret key, region ap-south-1, output json
```

In the AWS console, open **Billing → Budgets** and make a budget of a few dollars with an email alert, so nothing is charged by surprise. Use the smallest sizes below and delete everything after grading (last section).

Pick a name for the photo bucket (it must be unique in the world) and keep it in a variable for the commands below:

```powershell
$Bucket = "ashoka-lostfound-photos-<your initials>"
$Region = "ap-south-1"
```

---

## E2. Private S3 bucket for photos

```powershell
aws s3api create-bucket --bucket $Bucket --region $Region --create-bucket-configuration LocationConstraint=$Region
aws s3api put-public-access-block --bucket $Bucket --public-access-block-configuration file://deploy/s3-public-access-block.json
aws s3api put-bucket-encryption --bucket $Bucket --server-side-encryption-configuration file://deploy/s3-encryption.json
aws s3api get-public-access-block --bucket $Bucket     # all four should be true
```

Nobody can open a file in this bucket directly, and the app never hands out a link to it. Every photo is read by the server and sent by the site's own page (`/photos/<id>/`), which checks the log-in each time, so a copied photo address opens the log-in page in an incognito window.

---

## E1. Database on AWS (RDS, Mumbai)

In the console, switch the region (top right) to **Asia Pacific (Mumbai) ap-south-1**, then **RDS → Create database**:

| Setting | Choose |
| --- | --- |
| Creation method | Standard create |
| Engine | PostgreSQL (default version) |
| Template | Free tier if it is offered, otherwise Dev/Test |
| DB instance identifier | `lostfound-db` |
| Master username | `lostfound_admin` |
| Master password | letters and digits only (other characters break the address below) |
| Instance class | db.t4g.micro (or db.t3.micro) |
| Storage | 20 GiB gp3, storage autoscaling off |
| Public access | **No** |
| VPC security group | Create new, name `lostfound-db-sg` |
| Additional configuration → Initial database name | `lostfound` |
| Backups | 1 day is enough |

When it shows **Available**, copy its **Endpoint**. Then open the security group `lostfound-db-sg` → **Edit inbound rules** → make the PostgreSQL (5432) rule's source `172.31.0.0/16` (only servers inside your own AWS network; the database stays off the internet).

Your database address is:

```
postgres://lostfound_admin:<password>@<endpoint>:5432/lostfound
```

---

## E3. The app on Elastic Beanstalk

From the project folder, on `main` after everything is merged:

```powershell
eb init lost-and-found -p python-3.13 -r ap-south-1
```

If it says the platform isn't found, run `eb platform list` and use the line that says *Python 3.13 running on 64bit Amazon Linux 2023*. Say **yes** to SSH and let it make a key pair (you need it once, below).

Make the secret key and create the site (one server, no load balancer, to keep it cheap). The `--cname` fixes the web address, so `ALLOWED_HOSTS` is known in advance:

```powershell
$Secret = python -c "import secrets; print(secrets.token_urlsafe(50))"
$Cname  = "ashoka-lostfound"     # becomes ashoka-lostfound.ap-south-1.elasticbeanstalk.com
$Db     = "postgres://lostfound_admin:<password>@<endpoint>:5432/lostfound"

eb create lostfound-env --single --instance_types t3.micro --cname $Cname `
  --envvars "SECRET_KEY=$Secret,DATABASE_URL=$Db,ALLOWED_HOSTS=$Cname.ap-south-1.elasticbeanstalk.com,CSRF_TRUSTED_ORIGINS=http://$Cname.ap-south-1.elasticbeanstalk.com,AWS_STORAGE_BUCKET_NAME=$Bucket"
```

Each deploy then does, by itself (`.ebextensions/01_django.config` and `.platform/`):

- `migrate` (database updates) on one server, and `collectstatic`
- nginx serves `/static/` and accepts uploads up to 60 MB (5 photos × 10 MB)
- the health check uses `/health/`
- cron jobs: `retry_matching` every 15 minutes and `expire_reports` every day at 03:00 IST

**Let the server use the bucket.** The server signs in to S3 with its instance role, so no AWS keys are stored in the app:

```powershell
(Get-Content deploy/s3-app-policy.json) -replace "BUCKET_NAME", $Bucket | Set-Content $env:TEMP\s3-policy.json
aws iam put-role-policy --role-name aws-elasticbeanstalk-ec2-role --policy-name LostFoundPhotos --policy-document file://$env:TEMP\s3-policy.json
```

**Campus places.** Each deploy loads the campus outline and the "Nearest place" list from OpenStreetMap by itself, if the list is still empty. If OpenStreetMap was busy, the deploy still works but the list stays empty: run `import_campus` by hand as below and read its message. Fix or add places at `/admin/` → Landmarks.

**Load the campus map and make an admin account** (once):

```powershell
eb ssh
```

then, on the server:

```bash
sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py import_campus
sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py createsuperuser
exit
```

Log in to `/admin/` with that account to set someone's role to Moderator.

**Emails.** Without these settings the site can't send anything: sign-up links only go to the server log, and since this update the log says so clearly. The simplest option for the demo is a Gmail account with an app password:

1. Use a Gmail account (not your Ashoka one). Turn on 2-Step Verification, then open myaccount.google.com/apppasswords and make an app password called "Lost and Found". Copy the 16 letters.
2. Set them on the live site (the `From` address is the Gmail account itself):

   ```powershell
   eb setenv EMAIL_HOST=smtp.gmail.com EMAIL_PORT=587 EMAIL_HOST_USER=<gmail address> EMAIL_HOST_PASSWORD=<16 letters, no spaces>
   ```

3. Test it from the server. It prints "Sent", or the exact reason it failed (for example a wrong app password):

   ```powershell
   eb ssh
   ```
   ```bash
   sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py send_test_email <your ashoka email>
   exit
   ```

If the test email lands in spam, mark it "Not spam". Ashoka's Gmail also holds back emails that link to a site Chrome calls dangerous, so fix the warning below as well.

**"Dangerous site" warning in Chrome.** Google's Safe Browsing marks new sites that look like a copy of a university log-in. The site now says on every page that it's a student project and never asks for the Ashoka password, and email addresses no longer appear in web addresses. Google still has to review it before the warning goes away:

1. Open search.google.com/search-console → **Add property** → **URL prefix** → `http://<cname>.ap-south-1.elasticbeanstalk.com/`.
2. Choose **HTML tag** and copy only the code inside `content="..."`. Set it and wait for the deploy to finish:

   ```powershell
   eb setenv GOOGLE_SITE_VERIFICATION=<that code>
   ```

3. Click **Verify**. Then open **Security & Manual actions → Security issues → Request review**. Explain: "This is a student project for CS-3810 at Ashoka University. It is a lost and found board with its own accounts; it does not collect university passwords." Google usually answers within a few days.

Until then, testers can click **Details → visit this unsafe site** in Chrome. Don't deploy to a new address to dodge the warning: it's flagged again quickly, and the review is what clears it.

**Photos private?** After deploying this version, give the server the two extra read rights in `deploy/s3-app-policy.json` (run the two "Let the server use the bucket" commands above again), then check:

```powershell
eb ssh
```
```bash
sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py check_photo_privacy
exit
```

Every line should start with `OK`. If it says photos are kept on this server, `AWS_STORAGE_BUCKET_NAME` isn't set: `eb setenv AWS_STORAGE_BUCKET_NAME=<bucket>`. Photos already uploaded to the server's folder stay there and are lost on the next deploy, so post them again.

**Demo moderator to share.** One moderator login that you can give to testers and the TA. It can use the Moderation page but not `/admin/`:

```powershell
eb ssh
```
```bash
sudo /var/app/venv/*/bin/python /var/app/current/scripts/eb_job.py make_demo_moderator
exit
```

It prints the email (`moderator.demo@ashoka.edu.in`) and a new random password. Running it again makes a new password, which logs nobody out but stops the old password working. After grading, run it with `--remove`.

**Later deploys:** commit, then `eb deploy`. `eb status` shows the address, `eb logs` the errors, `eb open` opens the site.

---

## E4. Check the live site, start to finish

Do this on a laptop **and** a phone, with two accounts (two browsers, or one private window):

| # | Check | Works? |
| --- | --- | --- |
| 1 | `http://<cname>.ap-south-1.elasticbeanstalk.com/health/` shows `ok` | |
| 2 | Sign up with an Ashoka email; a non-Ashoka email is refused; the link arrives and logs you in | |
| 3 | Map loads with the campus outline and pins; filters work | |
| 4 | Post a **lost** report with 2 photos and a pin; the photos show on the report page | |
| 5 | A wrong file (a PDF) or a 6th photo gives a clear message and keeps the form | |
| 6 | Add 3 visited places, drag one, reorder, reload: the order stays | |
| 7 | Second account posts a matching **found** report: within seconds it appears under Possible matches | |
| 8 | Accept the match; the chat opens; messages arrive in both browsers within 15 seconds | |
| 9 | Owner taps **I got it back**, finder taps **I handed it over**: both reports Recovered, chat read-only | |
| 10 | Browse page filters by category, date and landmark | |
| 11 | Flag a report; the moderator account hides it with a reason | |
| 12 | Right-click a photo → **Copy image address**, paste it in an incognito window: you get the log-in page, not the photo | |
| 13 | `eb ssh`, then `sudo cat /var/log/lostfound-jobs.log` shows the 15-minute matching job running | |

When it all works, put the link in the README (**Live site**) and in the Tracker (E4).

---

## After grading: delete everything

```powershell
eb terminate lostfound-env
aws s3 rm s3://$Bucket --recursive
aws s3api delete-bucket --bucket $Bucket
```

Then delete `lostfound-db` in the RDS console (no final snapshot).
