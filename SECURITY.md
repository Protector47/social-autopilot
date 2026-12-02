# Security policy

## Supported versions

Security fixes go into the latest release on the `main` branch.

## Reporting a vulnerability

Please do not open a public issue for security problems. Use GitHub's
[private vulnerability reporting](https://github.com/Protector47/social-autopilot/security/advisories/new)
for this repository. Include steps to reproduce and the impact you expect.
You should get a first response within five working days.

## How the tool handles credentials

- API keys and OAuth tokens are read only from environment variables. The tool
  does not write them to disk, to the state directory, or to logs.
- Error messages from publishers are built from the API response body and the
  HTTP status. Request headers are never echoed.
- The `.gitignore` excludes `.env` files, token JSON files, and the state
  directory.

## Recommendations for users

- Use the narrowest scopes: `tweet.write tweet.read users.read` on X and
  `w_member_social` on LinkedIn.
- Keep tokens in a secret manager or CI secrets, not in the config YAML.
- Rotate tokens if a machine that ran `publish --live` is compromised.
- Review drafts before approving. The approval gate exists because model output
  can be wrong, off brand, or manipulated by prompt injection in source
  material.
