"""Credential formats, vendored from gitleaks' default config: what a key of each vendor
looks like, and nothing judged by the name it is set under (decision 0140).

Made by `tools/vendor_gitleaks.py` from
gitleaks/gitleaks@5f6ec56cfa6f8c67648d863582c7ae2f206d5c1c, config/gitleaks.toml: run it again
to take a newer config, never edit this by hand. Each rule is gitleaks' own: its keywords (a
rule is run only where one occurs), its regex translated from RE2 to Python (compiled ASCII, as
RE2 reads word, digit and space classes), the group holding the secret, the entropy the secret
must exceed, and its allowlist. Left out, as finding a value by its name or as no format of a
token's own: adafruit-api-key, adobe-client-id, airtable-api-key, algolia-api-key,
alibaba-secret-key, asana-client-id, asana-client-secret, atlassian-api-token, beamer-api-token,
bitbucket-client-id, bitbucket-client-secret, bittrex-access-key, bittrex-secret-key,
cisco-meraki-api-key, cloudflare-api-key, cloudflare-global-api-key, codecov-access-token,
cohere-api-token, coinbase-access-token, confluent-access-token, confluent-secret-key,
contentful-delivery-api-token, curl-auth-header, curl-auth-user, datadog-access-token,
defined-networking-api-token, discord-api-token, discord-client-id, discord-client-secret,
droneci-access-token, dropbox-api-token, dropbox-long-lived-api-token,
dropbox-short-lived-api-token, etsy-access-token, facebook-access-token, facebook-secret,
fastly-api-token, finicity-api-token, finicity-client-secret, finnhub-access-token,
flickr-access-token, freemius-secret-key, freshbooks-access-token, generic-api-key,
gitter-access-token, gocardless-api-token, hashicorp-tf-password, heroku-api-key,
hubspot-api-key, intercom-api-key, jfrog-api-key, jfrog-identity-token, kraken-access-token,
kubernetes-secret-yaml, kucoin-access-token, kucoin-secret-key, launchdarkly-access-token,
linear-client-secret, linkedin-client-id, linkedin-client-secret, lob-api-key, lob-pub-api-key,
looker-client-id, looker-client-secret, mailchimp-api-key, mailgun-private-api-token,
mailgun-pub-key, mailgun-signing-key, mapbox-api-token, mattermost-access-token,
messagebird-api-token, messagebird-client-id, netlify-access-token, new-relic-browser-api-token,
new-relic-insert-key, new-relic-user-api-id, new-relic-user-api-key, nuget-config-password,
nytimes-access-token, okta-access-token, plaid-api-token, plaid-client-id, plaid-secret-key,
private-key, privateai-api-token, rapidapi-access-token, sendbird-access-id,
sendbird-access-token, sentry-access-token, sidekiq-secret, snyk-api-token, sonar-api-token,
sourcegraph-access-token, squarespace-access-token, sumologic-access-id, sumologic-access-token,
telegram-bot-api-token, travisci-access-token, twilio-api-key, twitch-api-token,
twitter-access-secret, twitter-access-token, twitter-api-key, twitter-api-secret,
twitter-bearer-token, typeform-api-token, vault-service-token, yandex-access-token,
yandex-api-key, yandex-aws-access-token, zendesk-secret-key.

gitleaks' licence:

MIT License

Copyright (c) 2019 Zachary Rice

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

UPSTREAM = {'repo': 'gitleaks/gitleaks', 'path': 'config/gitleaks.toml', 'commit': '5f6ec56cfa6f8c67648d863582c7ae2f206d5c1c', 'license': 'MIT'}

# (id, keywords, regex, secret group, entropy, allowed regexes, allowed paths)
RULES = (
    ('1password-secret-key', ('a3-',), '\\bA3-[A-Z0-9]{6}-(?:(?:[A-Z0-9]{11})|(?:[A-Z0-9]{6}-[A-Z0-9]{5}))-[A-Z0-9]{5}-[A-Z0-9]{5}-[A-Z0-9]{5}\\b', 0, 3.8, (), ()),
    ('1password-service-account-token', ('ops_',), 'ops_eyJ[a-zA-Z0-9+/]{250,}={0,3}', 0, 4.0, (), ()),
    ('adobe-client-secret', ('p8e-',), '\\b(p8e-(?i:[a-z0-9]{32}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('age-secret-key', ('age-secret-key-1',), 'AGE-SECRET-KEY-1[QPZRY9X8GF2TVDW0S3JN54KHCE6MUA7L]{58}', 0, 0.0, (), ()),
    ('airtable-personnal-access-token', ('airtable',), '\\b(pat[0-9A-Za-z]{14}\\.[a-f0-9]{64})\\b', 0, 0.0, (), ()),
    ('alibaba-access-key-id', ('ltai',), '\\b(LTAI(?i:[a-z0-9]{20}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('anthropic-admin-api-key', ('sk-ant-admin01',), '\\b(sk-ant-admin01-[a-zA-Z0-9_\\-]{93}AA)(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 0.0, (), ()),
    ('anthropic-api-key', ('sk-ant-api03',), '\\b(sk-ant-api03-[a-zA-Z0-9_\\-]{93}AA)(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 0.0, (), ()),
    ('artifactory-api-key', ('akcp',), '\\bAKCp[A-Za-z0-9]{69}\\b', 0, 4.5, (), ()),
    ('artifactory-reference-token', ('cmvmd',), '\\bcmVmd[A-Za-z0-9]{59}\\b', 0, 4.5, (), ()),
    ('authress-service-client-access-key', ('sc_', 'ext_', 'scauth_', 'authress_'), '\\b((?:sc|ext|scauth|authress)_(?i:[a-z0-9]{5,30}\\.[a-z0-9]{4,6}\\.(?-i:acc)[_-][a-z0-9-]{10,32}\\.[a-z0-9+/_=-]{30,120}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('aws-access-token', ('a3t', 'akia', 'asia', 'abia', 'acca'), '\\b((?:A3T[A-Z0-9]|AKIA|ASIA|ABIA|ACCA)[A-Z2-7]{16})\\b', 0, 3.0, ('.+EXAMPLE$',), ()),
    ('aws-amazon-bedrock-api-key-long-lived', ('absk',), '\\b(ABSK[A-Za-z0-9+/]{109,269}={0,2})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('aws-amazon-bedrock-api-key-short-lived', ('bedrock-api-key-',), 'bedrock-api-key-YmVkcm9jay5hbWF6b25hd3MuY29t', 0, 3.0, (), ()),
    ('azure-ad-client-secret', ('q~',), '(?:^|[\\\\\'"\\x60\\s>=:(,)])([a-zA-Z0-9_~.]{3}\\dQ~[a-zA-Z0-9_~.-]{31,34})(?:$|[\\\\\'"\\x60\\s<),])', 0, 3.0, (), ()),
    ('clickhouse-cloud-api-secret-key', ('4b1d',), '\\b(4b1d[A-Za-z0-9]{38})\\b', 0, 3.0, (), ()),
    ('clojars-api-token', ('clojars_',), '(?i)CLOJARS_[a-z0-9]{60}', 0, 2.0, (), ()),
    ('cloudflare-origin-ca-key', ('cloudflare', 'v1.0-'), '\\b(v1\\.0-[a-f0-9]{24}-[a-f0-9]{146})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('databricks-api-token', ('dapi',), '\\b(dapi[a-f0-9]{32}(?:-\\d)?)(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('digitalocean-access-token', ('doo_v1_',), '\\b(doo_v1_[a-f0-9]{64})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('digitalocean-pat', ('dop_v1_',), '\\b(dop_v1_[a-f0-9]{64})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('digitalocean-refresh-token', ('dor_v1_',), '(?i)\\b(dor_v1_[a-f0-9]{64})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 0.0, (), ()),
    ('doppler-api-token', ('dp.pt.',), 'dp\\.pt\\.(?i:[a-z0-9]{43})', 0, 2.0, (), ()),
    ('duffel-api-token', ('duffel_',), 'duffel_(?:test|live)_(?i:[a-z0-9_\\-=]{43})', 0, 2.0, (), ()),
    ('dynatrace-api-token', ('dt0c01.',), 'dt0c01\\.(?i:[a-z0-9]{24}\\.[a-z0-9]{64})', 0, 4.0, (), ()),
    ('easypost-api-token', ('ezak',), '\\bEZAK(?i:[a-z0-9]{54}\\b)', 0, 2.0, (), ()),
    ('easypost-test-api-token', ('eztk',), '\\bEZTK(?i:[a-z0-9]{54}\\b)', 0, 2.0, (), ()),
    ('facebook-page-access-token', ('eaam', 'eaac'), '\\b(EAA[MC](?i:[a-z0-9]{100,}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 4.0, (), ()),
    ('flutterwave-encryption-key', ('flwseck_test',), 'FLWSECK_TEST-(?i:[a-h0-9]{12})', 0, 2.0, (), ()),
    ('flutterwave-public-key', ('flwpubk_test',), 'FLWPUBK_TEST-(?i:[a-h0-9]{32}-X)', 0, 2.0, (), ()),
    ('flutterwave-secret-key', ('flwseck_test',), 'FLWSECK_TEST-(?i:[a-h0-9]{32}-X)', 0, 2.0, (), ()),
    ('flyio-access-token', ('fo1_', 'fm1', 'fm2_'), '\\b((?:fo1_[\\w-]{43}|fm1[ar]_[a-zA-Z0-9+\\/]{100,}={0,3}|fm2_[a-zA-Z0-9+\\/]{100,}={0,3}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 4.0, (), ()),
    ('frameio-api-token', ('fio-u-',), 'fio-u-(?i:[a-z0-9\\-_=]{64})', 0, 0.0, (), ()),
    ('gcp-api-key', ('aiza',), '\\b(AIza[\\w-]{35})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 4.0, ('AIzaSyabcdefghijklmnopqrstuvwxyz1234567', 'AIzaSyAnLA7NfeLquW1tJFpx_eQCxoX-oo6YyIs', 'AIzaSyCkEhVjf3pduRDt6d1yKOMitrUEke8agEM', 'AIzaSyDMAScliyLx7F0NPDEJi1QmyCgHIAODrlU', 'AIzaSyD3asb-2pEZVqMkmL6M9N6nHZRR_znhrh0', 'AIzayDNSXIbFmlXbIE6mCzDLQAqITYefhixbX4A', 'AIzaSyAdOS2zB6NCsk1pCdZ4-P6GBdi_UUPwX7c', 'AIzaSyASWm6HmTMdYWpgMnjRBjxcQ9CKctWmLd4', 'AIzaSyANUvH9H9BsUccjsu2pCmEkOPjjaXeDQgY', 'AIzaSyA5_iVawFQ8ABuTZNUdcwERLJv_a_p4wtM', 'AIzaSyA4UrcGxgwQFTfaI3no3t7Lt1sjmdnP5sQ', 'AIzaSyDSb51JiIcB6OJpwwMicseKRhhrOq1cS7g', 'AIzaSyBF2RrAIm4a0mO64EShQfqfd2AFnzAvvuU', 'AIzaSyBcE-OOIbhjyR83gm4r2MFCu4MJmprNXsw', 'AIzaSyB8qGxt4ec15vitgn44duC5ucxaOi4FmqE', 'AIzaSyA8vmApnrHNFE0bApF4hoZ11srVL_n0nvY'), ()),
    ('github-app-token', ('ghu_', 'ghs_'), '(?:ghu|ghs)_[0-9a-zA-Z]{36}', 0, 3.0, (), ('(?:^|/)@octokit/auth-token/README\\.md$',)),
    ('github-fine-grained-pat', ('github_pat_',), 'github_pat_\\w{82}', 0, 3.0, (), ()),
    ('github-oauth', ('gho_',), 'gho_[0-9a-zA-Z]{36}', 0, 3.0, (), ()),
    ('github-pat', ('ghp_',), 'ghp_[0-9a-zA-Z]{36}', 0, 3.0, (), ('(?:^|/)@octokit/auth-token/README\\.md$',)),
    ('github-refresh-token', ('ghr_',), 'ghr_[0-9a-zA-Z]{36}', 0, 3.0, (), ()),
    ('gitlab-cicd-job-token', ('glcbt-',), 'glcbt-[0-9a-zA-Z]{1,5}_[0-9a-zA-Z_-]{20}', 0, 3.0, (), ()),
    ('gitlab-deploy-token', ('gldt-',), 'gldt-[0-9a-zA-Z_\\-]{20}', 0, 3.0, (), ()),
    ('gitlab-feature-flag-client-token', ('glffct-',), 'glffct-[0-9a-zA-Z_\\-]{20}', 0, 3.0, (), ()),
    ('gitlab-feed-token', ('glft-',), 'glft-[0-9a-zA-Z_\\-]{20}', 0, 3.0, (), ()),
    ('gitlab-incoming-mail-token', ('glimt-',), 'glimt-[0-9a-zA-Z_\\-]{25}', 0, 3.0, (), ()),
    ('gitlab-kubernetes-agent-token', ('glagent-',), 'glagent-[0-9a-zA-Z_\\-]{50}', 0, 3.0, (), ()),
    ('gitlab-oauth-app-secret', ('gloas-',), 'gloas-[0-9a-zA-Z_\\-]{64}', 0, 3.0, (), ()),
    ('gitlab-pat', ('glpat-',), 'glpat-[\\w-]{20}', 0, 3.0, (), ()),
    ('gitlab-pat-routable', ('glpat-',), '\\bglpat-[0-9a-zA-Z_-]{27,300}\\.[0-9a-z]{2}[0-9a-z]{7}\\b', 0, 4.0, (), ()),
    ('gitlab-ptt', ('glptt-',), 'glptt-[0-9a-f]{40}', 0, 3.0, (), ()),
    ('gitlab-rrt', ('gr1348941',), 'GR1348941[\\w-]{20}', 0, 3.0, (), ()),
    ('gitlab-runner-authentication-token', ('glrt-',), 'glrt-[0-9a-zA-Z_\\-]{20}', 0, 3.0, (), ()),
    ('gitlab-runner-authentication-token-routable', ('glrt-',), '\\bglrt-t\\d_[0-9a-zA-Z_\\-]{27,300}\\.[0-9a-z]{2}[0-9a-z]{7}\\b', 0, 4.0, (), ()),
    ('gitlab-scim-token', ('glsoat-',), 'glsoat-[0-9a-zA-Z_\\-]{20}', 0, 3.0, (), ()),
    ('gitlab-session-cookie', ('_gitlab_session=',), '_gitlab_session=[0-9a-z]{32}', 0, 3.0, (), ()),
    ('grafana-api-key', ('eyjrijoi',), '(?i)\\b(eyJrIjoi[A-Za-z0-9]{70,400}={0,3})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('grafana-cloud-api-token', ('glc_',), '(?i)\\b(glc_[A-Za-z0-9+/]{32,400}={0,3})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('grafana-service-account-token', ('glsa_',), '(?i)\\b(glsa_[A-Za-z0-9]{32}_[A-Fa-f0-9]{8})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('harness-api-key', ('pat.', 'sat.'), '(?:pat|sat)\\.[a-zA-Z0-9_-]{22}\\.[a-zA-Z0-9]{24}\\.[a-zA-Z0-9]{20}', 0, 0.0, (), ()),
    ('hashicorp-tf-api-token', ('atlasv1',), '(?i)[a-z0-9]{14}\\.(?-i:atlasv1)\\.[a-z0-9\\-_=]{60,70}', 0, 3.5, (), ()),
    ('heroku-api-key-v2', ('hrku-aa',), '\\b((HRKU-AA[0-9a-zA-Z_-]{58}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 4.0, (), ()),
    ('huggingface-access-token', ('hf_',), '\\b(hf_(?i:[a-z]{34}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('huggingface-organization-api-token', ('api_org_',), '\\b(api_org_(?i:[a-z]{34}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('infracost-api-token', ('ico-',), '\\b(ico-[a-zA-Z0-9]{32})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('intra42-client-secret', ('intra', 's-s4t2ud-', 's-s4t2af-'), '\\b(s-s4t2(?:ud|af)-(?i:[abcdef0123456789]{64}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('jwt', ('ey',), '\\b(ey[a-zA-Z0-9]{17,}\\.ey[a-zA-Z0-9\\/\\\\_-]{17,}\\.(?:[a-zA-Z0-9\\/\\\\_-]{10,}={0,2})?)(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('jwt-base64', ('zxlk',), '\\bZXlK(?:(?P<alg>aGJHY2lPaU)|(?P<apu>aGNIVWlPaU)|(?P<apv>aGNIWWlPaU)|(?P<aud>aGRXUWlPaU)|(?P<b64>aU5qUWlP)|(?P<crit>amNtbDBJanBi)|(?P<cty>amRIa2lPaU)|(?P<epk>bGNHc2lPbn)|(?P<enc>bGJtTWlPaU)|(?P<jku>cWEzVWlPaU)|(?P<jwk>cWQyc2lPb)|(?P<iss>cGMzTWlPaU)|(?P<iv>cGRpSTZJ)|(?P<kid>cmFXUWlP)|(?P<key_ops>clpYbGZiM0J6SWpwY)|(?P<kty>cmRIa2lPaUp)|(?P<nonce>dWIyNWpaU0k2)|(?P<p2c>d01tTWlP)|(?P<p2s>d01uTWlPaU)|(?P<ppt>d2NIUWlPaU)|(?P<sub>emRXSWlPaU)|(?P<svt>emRuUWlP)|(?P<tag>MFlXY2lPaU)|(?P<typ>MGVYQWlPaUp)|(?P<url>MWNtd2l)|(?P<use>MWMyVWlPaUp)|(?P<ver>MlpYSWlPaU)|(?P<version>MlpYSnphVzl1SWpv)|(?P<x>NElqb2)|(?P<x5c>NE5XTWlP)|(?P<x5t>NE5YUWlPaU)|(?P<x5ts256>NE5YUWpVekkxTmlJNkl)|(?P<x5u>NE5YVWlPaU)|(?P<zip>NmFYQWlPaU))[a-zA-Z0-9\\/\\\\_+\\-\\r\\n]{40,}={0,2}', 0, 2.0, (), ()),
    ('linear-api-key', ('lin_api_',), 'lin_api_(?i:[a-z0-9]{40})', 0, 2.0, (), ()),
    ('maxmind-license-key', ('_mmk',), '\\b([A-Za-z0-9]{6}_[A-Za-z0-9]{29}_mmk)(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 4.0, (), ()),
    ('microsoft-teams-webhook', ('webhook.office.com', 'webhookb2', 'incomingwebhook'), 'https://[a-z0-9]+\\.webhook\\.office\\.com/webhookb2/[a-z0-9]{8}-([a-z0-9]{4}-){3}[a-z0-9]{12}@[a-z0-9]{8}-([a-z0-9]{4}-){3}[a-z0-9]{12}/IncomingWebhook/[a-z0-9]{32}/[a-z0-9]{8}-([a-z0-9]{4}-){3}[a-z0-9]{12}', 0, 0.0, (), ()),
    ('notion-api-token', ('ntn_',), '\\b(ntn_[0-9]{11}[A-Za-z0-9]{32}[A-Za-z0-9]{3})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 4.0, (), ()),
    ('npm-access-token', ('npm_',), '(?i)\\b(npm_[a-z0-9]{36})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('octopus-deploy-api-key', ('api-',), '\\b(API-[A-Z0-9]{26})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('openai-api-key', ('t3blbkfj',), '\\b(sk-(?:proj|svcacct|admin)-(?:[A-Za-z0-9_-]{74}|[A-Za-z0-9_-]{58})T3BlbkFJ(?:[A-Za-z0-9_-]{74}|[A-Za-z0-9_-]{58})\\b|sk-[a-zA-Z0-9]{20}T3BlbkFJ[a-zA-Z0-9]{20})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('openshift-user-token', ('sha256~',), '\\b(sha256~[\\w-]{43})(?:[^\\w-]|\\Z)', 0, 3.5, (), ()),
    ('perplexity-api-key', ('pplx-',), '\\b(pplx-[a-zA-Z0-9]{48})(?:[\\x60\'"\\s;]|\\\\[nr]|$|\\b)', 0, 4.0, (), ()),
    ('planetscale-api-token', ('pscale_tkn_',), '\\b(pscale_tkn_(?i:[\\w=\\.-]{32,64}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('planetscale-oauth-token', ('pscale_oauth_',), '\\b(pscale_oauth_[\\w=\\.-]{32,64})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('planetscale-password', ('pscale_pw_',), '(?i)\\b(pscale_pw_(?i:[\\w=\\.-]{32,64}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('postman-api-token', ('pmak-',), '\\b(PMAK-(?i:[a-f0-9]{24}\\-[a-f0-9]{34}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('prefect-api-token', ('pnu_',), '\\b(pnu_[a-zA-Z0-9]{36})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('pulumi-api-token', ('pul-',), '\\b(pul-[a-f0-9]{40})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('pypi-upload-token', ('pypi-ageichlwas5vcmc',), 'pypi-AgEIcHlwaS5vcmc[\\w-]{50,1000}', 0, 3.0, (), ()),
    ('readme-api-token', ('rdme_',), '\\b(rdme_[a-z0-9]{70})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('rubygems-api-token', ('rubygems_',), '\\b(rubygems_[a-f0-9]{48})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('scalingo-api-token', ('tk-us-',), '\\b(tk-us-[\\w-]{48})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('sendgrid-api-token', ('sg.',), '\\b(SG\\.(?i:[a-z0-9=_\\-\\.]{66}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('sendinblue-api-token', ('xkeysib-',), '\\b(xkeysib-[a-f0-9]{64}\\-(?i:[a-z0-9]{16}))(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('sentry-org-token', ('sntrys_eyjpyxqio',), '\\bsntrys_eyJpYXQiO[a-zA-Z0-9+/]{10,200}(?:LCJyZWdpb25fdXJs|InJlZ2lvbl91cmwi|cmVnaW9uX3VybCI6)[a-zA-Z0-9+/]{10,200}={0,2}_[a-zA-Z0-9+/]{43}(?:[^a-zA-Z0-9+/]|\\Z)', 0, 4.5, (), ()),
    ('sentry-user-token', ('sntryu_',), '\\b(sntryu_[a-f0-9]{64})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.5, (), ()),
    ('settlemint-application-access-token', ('sm_aat',), '\\b(sm_aat_[a-zA-Z0-9]{16})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('settlemint-personal-access-token', ('sm_pat',), '\\b(sm_pat_[a-zA-Z0-9]{16})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('settlemint-service-access-token', ('sm_sat',), '\\b(sm_sat_[a-zA-Z0-9]{16})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 3.0, (), ()),
    ('shippo-api-token', ('shippo_',), '\\b(shippo_(?:live|test)_[a-fA-F0-9]{40})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('shopify-access-token', ('shpat_',), 'shpat_[a-fA-F0-9]{32}', 0, 2.0, (), ()),
    ('shopify-custom-access-token', ('shpca_',), 'shpca_[a-fA-F0-9]{32}', 0, 2.0, (), ()),
    ('shopify-private-app-access-token', ('shppa_',), 'shppa_[a-fA-F0-9]{32}', 0, 2.0, (), ()),
    ('shopify-shared-secret', ('shpss_',), 'shpss_[a-fA-F0-9]{32}', 0, 2.0, (), ()),
    ('sidekiq-sensitive-url', ('gems.contribsys.com', 'enterprise.contribsys.com'), '(?i)\\bhttps?://([a-f0-9]{8}:[a-f0-9]{8})@(?:gems.contribsys.com|enterprise.contribsys.com)(?:[\\/|\\#|\\?|:]|$)', 0, 0.0, (), ()),
    ('slack-app-token', ('xapp',), '(?i)xapp-\\d-[A-Z0-9]+-\\d+-[a-z0-9]+', 0, 2.0, (), ()),
    ('slack-bot-token', ('xoxb',), 'xoxb-[0-9]{10,13}-[0-9]{10,13}[a-zA-Z0-9-]*', 0, 3.0, (), ()),
    ('slack-config-access-token', ('xoxe.xoxb-', 'xoxe.xoxp-'), '(?i)xoxe.xox[bp]-\\d-[A-Z0-9]{163,166}', 0, 2.0, (), ()),
    ('slack-config-refresh-token', ('xoxe-',), '(?i)xoxe-\\d-[A-Z0-9]{146}', 0, 2.0, (), ()),
    ('slack-legacy-bot-token', ('xoxb',), 'xoxb-[0-9]{8,14}-[a-zA-Z0-9]{18,26}', 0, 2.0, (), ()),
    ('slack-legacy-token', ('xoxo', 'xoxs'), 'xox[os]-\\d+-\\d+-\\d+-[a-fA-F\\d]+', 0, 2.0, (), ()),
    ('slack-legacy-workspace-token', ('xoxa', 'xoxr'), 'xox[ar]-(?:\\d-)?[0-9a-zA-Z]{8,48}', 0, 2.0, (), ()),
    ('slack-user-token', ('xoxp-', 'xoxe-'), 'xox[pe](?:-[0-9]{10,13}){3}-[a-zA-Z0-9-]{28,34}', 0, 2.0, (), ()),
    ('slack-webhook-url', ('hooks.slack.com',), '(?:https?://)?hooks.slack.com/(?:services|workflows|triggers)/[A-Za-z0-9+/]{43,56}', 0, 0.0, (), ()),
    ('square-access-token', ('sq0atp-', 'eaaa'), '\\b((?:EAAA|sq0atp-)[\\w-]{22,60})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('stripe-access-token', ('sk_test', 'sk_live', 'sk_prod', 'rk_test', 'rk_live', 'rk_prod'), '\\b((?:sk|rk)_(?:test|live|prod)_[a-zA-Z0-9]{10,99})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 2.0, (), ()),
    ('vault-batch-token', ('hvb.',), '\\b(hvb\\.[\\w-]{138,300})(?:[\\x60\'"\\s;]|\\\\[nr]|$)', 0, 4.0, (), ()),
)

ALLOWED = ('(?i)^true|false|null$', '^(?i:a+|b+|c+|d+|e+|f+|g+|h+|i+|j+|k+|l+|m+|n+|o+|p+|q+|r+|s+|t+|u+|v+|w+|x+|y+|z+|\\*+|\\.+)$', '^\\$(?:\\d+|{\\d+})$', '^\\$(?:[A-Z_]+|[a-z_]+)$', '^\\${(?:[A-Z_]+|[a-z_]+)}$', '^\\{\\{[ \\t]*[\\w ().|]+[ \\t]*}}$', '^\\$\\{\\{[ \\t]*(?:(?:env|github|secrets|vars)(?:\\.[A-Za-z]\\w+)+[\\w "\'&./=|]*)[ \\t]*}}$', '^%(?:[A-Z_]+|[a-z_]+)%$', '^%[+\\-# 0]?[bcdeEfFgGoOpqstTUvxX]$', '^\\{\\d{0,2}}$', '^@(?:[A-Z_]+|[a-z_]+)@$', '^/Users/(?i:[a-z0-9]+/[\\w .-/]+$)', '^/(?:bin|etc|home|opt|tmp|usr|var)/[\\w ./-]+$')
ALLOWED_PATHS = ('gitleaks\\.toml', '(?i)\\.(?:bmp|gif|jpe?g|png|svg|tiff?)$', '(?i)\\.(?:eot|[ot]tf|woff2?)$', '(?i)\\.(?:docx?|xlsx?|pdf|bin|socket|vsidx|v2|suo|wsuo|.dll|pdb|exe|gltf)$', 'go\\.(?:mod|sum|work(?:\\.sum)?)$', '(?:^|/)vendor/modules\\.txt$', '(?:^|/)vendor/(?:github\\.com|golang\\.org/x|google\\.golang\\.org|gopkg\\.in|istio\\.io|k8s\\.io|sigs\\.k8s\\.io)(?:/.*)?$', '(?:^|/)gradlew(?:\\.bat)?$', '(?:^|/)gradle\\.lockfile$', '(?:^|/)mvnw(?:\\.cmd)?$', '(?:^|/)\\.mvn/wrapper/MavenWrapperDownloader\\.java$', '(?:^|/)node_modules(?:/.*)?$', '(?:^|/)(?:deno\\.lock|npm-shrinkwrap\\.json|package-lock\\.json|pnpm-lock\\.yaml|yarn\\.lock)$', '(?:^|/)bower_components(?:/.*)?$', '(?:^|/)(?:angular|bootstrap|jquery(?:-?ui)?|plotly|swagger-?ui)[a-zA-Z0-9.-]*(?:\\.min)?\\.js(?:\\.map)?$', '(?:^|/)javascript\\.json$', '(?:^|/)(?:Pipfile|poetry)\\.lock$', '(?i)(?:^|/)(?:v?env|virtualenv)/lib(?:64)?(?:/.*)?$', '(?i)(?:^|/)(?:lib(?:64)?/python[23](?:\\.\\d{1,2})+|python/[23](?:\\.\\d{1,2})+/lib(?:64)?)(?:/.*)?$', '(?i)(?:^|/)[a-z0-9_.]+-[0-9.]+\\.dist-info(?:/.+)?$', '(?:^|/)vendor/(?:bundle|ruby)(?:/.*?)?$', '\\.gem$', 'verification-metadata\\.xml', 'Database.refactorlog', '(?:^|/)\\.git$')
STOPWORDS = ('014df517-39d1-4453-b7b3-9930c563627c', 'abcdefghijklmnopqrstuvwxyz')
