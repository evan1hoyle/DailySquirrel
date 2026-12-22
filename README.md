# Daily Squirrel

[chesteracornson.com](https://chesteracornson.com), plus a daily squirrel photo and fact by email.

## How the emails work

- The site's form calls `signup_server.py`, which emails a confirmation link through
  [Resend](https://resend.com). Only after someone confirms is their address added to the
  "Daily Squirrel" segment in Resend.
- `sender.py` runs at 8 am Eastern and asks Resend to send that day's email to the segment.
  Resend handles unsubscribes.
- Subscriber addresses are kept only in Resend. The server does not write them to files or logs.

To add someone by hand, add them as a contact in the
[Resend dashboard](https://resend.com/audience) and put them in the "Daily Squirrel" segment.

Resend's free plan covers 1,000 contacts and 100 single emails (such as confirmations) a day.
The sign-up service stops at 80 confirmations a day.

## The daily blog

`update_blog.py` writes Chester's post with Gemini after 8 am Eastern. It runs every hour from the
`deploy` user's crontab and does nothing once that day's post exists, so failed attempts are retried.

These are kept on the server and not in git, so back them up:

- `website/html/blog_archive.json`: all the posts
- `lore.txt`: the background story Gemini follows; edit it to steer the plot
- `~/.config/chester-blog.env`: `GEMINI_API_KEY`

The log is `~/chester-blog.log`.

## Server setup

1. Add `chesteracornson.com` at <https://resend.com/domains>, create the DNS records it shows,
   and wait until it says "Verified".
2. Create an API key with "Full access" at <https://resend.com/api-keys>. Optionally, get an
   [Unsplash](https://unsplash.com/developers) access key; without one, the emails use the site's photos.
3. On the server, with this repo in `/var/www/chesteracornson`:

   ```sh
   sudo bash /var/www/chesteracornson/setup/install.sh
   ```

It asks for the keys and stores them in `/etc/dailysquirrel.env`, readable only by root. It is safe
to run again, and should be after changing anything in `setup/`.

## Useful commands on the server

```sh
systemctl list-timers squirrel-daily.timer     # when the next email goes out
sudo systemctl start squirrel-daily            # send today's email now (at most once a day)
sudo journalctl -u squirrel-daily -u squirrel-signup -n 50
```

`python3 sender.py --preview` prints an email without sending anything.
