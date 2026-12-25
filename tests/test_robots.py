from seo_fixer.robots import RobotsPolicy


def test_user_agent_specific_and_allow_precedence():
    policy = RobotsPolicy.parse("""
User-agent: *
Disallow: /private/
Allow: /private/public
Crawl-delay: 2

User-agent: SEO-Fixer
Disallow: /blocked$
Allow: /blocked-open
Crawl-delay: 3
""")
    assert policy.allowed("https://example.com/private/secret", "OtherBot/1") is False
    assert policy.allowed("https://example.com/private/public", "OtherBot/1") is True
    assert policy.allowed("https://example.com/private/secret", "SEO-Fixer/0.1") is True
    assert policy.allowed("https://example.com/blocked", "SEO-Fixer/0.1") is False
    assert policy.allowed("https://example.com/blocked-open", "SEO-Fixer/0.1") is True
    assert policy.delay("SEO-Fixer/0.1") == 3


def test_wildcard_and_fail_closed():
    p = RobotsPolicy.parse("User-agent: *\nDisallow: /*?print=1$")
    assert p.allowed("https://example.com/a?print=1", "bot") is False
    assert RobotsPolicy(default_allow=False).allowed("https://example.com/", "bot") is False
