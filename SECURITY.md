# Security and sensitive reports

This preview is for local synthetic investigations. There is no supported production release or patch SLA. Do not connect to production systems, enable hosted calls, publish the demo ports, paste private logs or rely on redaction to make real data safe.

## Report privately

The designated channel is GitHub Private Vulnerability Reporting for [Mr-Oggy-bot/TraceOps](https://github.com/Mr-Oggy-bot/TraceOps). Keep sensitive details out of issues, pull requests, screenshots and the conduct mailbox.

Sign in to GitHub, open the public repository’s **Security** tab, select **Report a vulnerability** and submit the private form. If that option is missing, withhold details until the owner restores the route.

Privately include the affected commit, environment, expected and observed behavior, minimal synthetic reproduction and impact. Exclude real credentials and customer data. Coordinate disclosure with the maintainer. The owner reviews impact, arranges a correction with regression coverage and communicates remediation when appropriate. No response deadline is promised.

## Local boundaries

The UI binds to loopback. The worker uses separate read and publication roles. Hosted calls are disabled in the community Compose file. Test containers have additional permissions on isolated data. Run trusted code locally. Keep generated passwords, named volumes and reports private. See [engineering notes](docs/ENGINEERING.md).
