# Daily Squirrel

[chesteracornson.com](https://chesteracornson.com): the diary of a squirrel, letters he answers by email, and a daily
squirrel photo and fact.

## How the emails work

- The site's form calls `signup_server.py`, which emails a confirmation link through
  [Resend](https://resend.com). Only after someone confirms is their address added to the
  "Daily Squirrel" segment in Resend.
- `sender.py` runs at 8 am Eastern, waits up to 15 minutes for that day's diary entry to include, and asks Resend to send that day's email to the segment.
  Resend handles unsubscribes.
- Subscriber addresses are kept only in Resend. The server does not write them to files or logs.

To add someone by hand, add them as a contact in the
[Resend dashboard](https://resend.com/audience) and put them in the "Daily Squirrel" segment.

Resend's free plan covers 1,000 contacts, counting both subscribers and account holders.

## The diary

`update_blog.py` writes Chester's entry with Gemini after 8 am Eastern. It runs every hour from the
`deploy` user's crontab and does nothing once that day's entry exists, so failed attempts are retried.

- `lore.txt` holds the fixed facts about Chester, Emily, Killer, Willow, Luna and Peanut. Edit it on the server to
  change the story; both the diary and the letters follow it.
- How he writes is in `VOICE` in `chester.py`. What an entry can be about is in `THREADS` in `update_blog.py`.
- `python3 update_blog.py --date 2026-12-01` adds an entry for an earlier day.

## Accounts and squeaks

Visitors make an account (username, name, email, password), confirm their email, and can then send Chester
a "squeak". `accounts.py` has Gemini write a reply from the lore and recent entries, and emails it to them.

- The server stores the username, name, a scrambled password and a Resend contact ID. The email address is only
  in Resend. Account holders get the daily email only if they ask for it.
- A squeak's text is erased once it is answered. If Gemini or Resend is down, it is retried for several hours.
- Limits: 3 squeaks a day per person and 30 in total, 40 confirmation, invitation or reset emails, and 25 emails from
  admins to account holders. Together these stay under Resend's free limit of 100 single emails a day.

## Games, XP and Peanut

`website/html/games.js` has the games and `play.py` keeps the score. Account holders earn XP from games (up to 100 a
game), squeaks (25) and leaving Peanut a daily acorn (10), with a limit of 600 XP a day. Scores are reported by the
browser, so the server refuses any that are faster than real play, but a determined cheat could still fake modest ones.
The leaderboard on the games page shows usernames only, and only to people who are logged in.

## Admins

Admins get an [admin page](https://chesteracornson.com/admin.html) to see everyone, add people to the
daily email without a confirmation, invite people to make accounts, make other admins, and email chosen people or the whole daily list. Only the owner can remove an admin.

Admins get a 6-digit code by email each time they log in, once they have a confirmed address. If email is ever broken and no
admin can get in, run this on the server, log in, then run it again with `unset-environment ADMIN_CODES` to turn codes back on:

```
sudo systemctl set-environment ADMIN_CODES=off && sudo systemctl restart squirrel-signup
```

The username `evan1hoyle` is reserved for the owner. `setup/install.sh` prints a private link for claiming it; run the
script again if the link has expired.

## Not in git, so back these up

On the server: `/var/lib/chester/chester.db` (accounts), `website/html/blog_archive.json` (entries), `lore.txt`,
`/etc/dailysquirrel.env` and `~/.config/chester-blog.env` (keys). The diary's log is `~/chester-blog.log`.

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
