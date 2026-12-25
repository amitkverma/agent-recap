"""Finding a branch's documents and tickets, and where they can be read."""

import unittest

from timelines import TimelineTest

import documents


class NamesTest(unittest.TestCase):
    def test_kinds(self):
        for path, kind in {
                "docs/prd/checkout.md": "prd", "PRD.md": "prd", "docs/product-requirements.md": "prd",
                "docs/adr/0001-use-sqlite.md": "adr", "docs/decisions/0002-x.md": "adr", "docs/specs/PRD-pay.md": "prd",
                "docs/tech-spec.md": "spec", "rfcs/12-sync.md": "spec", "docs/design_doc.md": "spec",
                "src/todos.spec.js": None, "docs/adr/README.md": None, "docs/adr/template.md": None,
                "docs/special.md": None, ".claude/skills/x/spec.md": None, "README.md": None}.items():
            self.assertEqual(documents.kind_of(path), kind, path)

    def test_sites(self):
        for remote, wanted in {
                "git@github.com:acme/shop.git": ("https://github.com/acme/shop", "github"),
                "git@github.com-work:acme/shop.git": ("https://github.com/acme/shop", "github"),
                "https://user:secret@gitlab.com/acme/web/shop.git": ("https://gitlab.com/acme/web/shop", "gitlab"),
                "ssh://git@gitlab.acme.dev:2222/web/shop.git": ("https://gitlab.acme.dev/web/shop", "gitlab"),
                "https://gitlab.acme.dev:8443/web/shop": ("https://gitlab.acme.dev:8443/web/shop", "gitlab"),
                "git@bitbucket.org:acme/shop.git": None, "/srv/git/github/shop.git": None, "": None,
                "javascript:alert(1)//github": None, "https://github.com:bad/x/y": None}.items():
            self.assertEqual(documents.site(remote), wanted, remote)


class DocumentsTest(TimelineTest):
    def on(self, branch, *paths, title="Write it down"):
        self.git("checkout", "-qB", branch)
        for path in paths:
            self.write(path, "About " + path + "\n")
        return self.commit(title)

    def pushed(self, *branches, remote="git@github.com:acme/shop.git"):
        """As after a push, without a remote to push to."""
        self.git("remote", "add", "origin", remote)
        for branch in branches:
            self.git("update-ref", "refs/remotes/origin/" + branch, branch)

    def found(self, branch):
        rows = self.page(branch)["documents"]
        self.assertEqual([row["kind"] for row in rows], ["prd", "adr", "spec", "jira"])
        return {row["kind"]: [(item["name"], item["url"] or item["why"]) for item in row["items"]] for row in rows}

    def test_links_to_the_pushed_branch(self):
        self.on("feature/pay#1", "docs/prd/pay now.md", "docs/adr/0001-cards.md")
        self.pushed("main", "feature/pay#1")
        self.on("feature/pay#1", "docs/tech-spec.md")
        self.assertEqual(self.found("feature/pay#1"), {
            "prd": [("pay now.md", "https://github.com/acme/shop/blob/feature/pay%231/docs/prd/pay%20now.md")],
            "adr": [("0001-cards.md", "https://github.com/acme/shop/blob/feature/pay%231/docs/adr/0001-cards.md")],
            "spec": [("tech-spec.md", "not_pushed")], "jira": []})

    def test_a_merged_document_is_linked_on_the_main_branch(self):
        self.on("pay", "docs/prd.md")
        self.merge("pay")
        self.pushed("main", "pay", remote="https://gitlab.com/acme/web/shop.git")
        self.assertEqual(self.found("pay")["prd"], [("prd.md", "https://gitlab.com/acme/web/shop/-/blob/main/docs/prd.md")])

    def test_says_why_there_is_no_link(self):
        self.on("pay", "docs/prd.md")
        self.assertEqual(self.found("pay")["prd"], [("prd.md", "no_remote")])
        self.pushed("main", "pay", remote="git@bitbucket.org:acme/shop.git")
        self.assertEqual(self.found("pay")["prd"], [("prd.md", "unknown_host")])

    def test_documents_named_in_a_prompt_count_only_if_they_exist(self):
        self.write("docs/specs/pay.md", "x\n")
        self.write("docs/specs/other.md", "x\n")
        self.commit("Specs")
        self.on("pay", "pay.py")
        self.turn("t1", "pay", prompt="Follow @docs/specs/pay.md, not docs/specs/gone.md or ../../spec.md or %s/docs/specs/pay.md"
                  % self.repo)
        self.assertEqual(self.found("pay")["spec"], [("pay.md", "no_remote")])

    def test_a_deleted_document_is_left_out(self):
        self.on("pay", "docs/prd.md")
        self.git("rm", "-q", "docs/prd.md")
        self.git("commit", "-qm", "Drop it")
        self.assertEqual(self.found("pay")["prd"], [])

    def test_only_some_are_listed(self):
        self.on("pay", *("docs/adr/%d-x.md" % n for n in range(8)))
        row = self.page("pay")["documents"][1]
        self.assertEqual((len(row["items"]), row["more"]), (5, 3))

    def test_tickets(self):
        self.on("feature/SHOP-12-pay", "pay.py", title="SHOP-14: read UTF-8 and SHA-256")
        self.turn("t1", "feature/SHOP-12-pay", prompt="See SHOP-15, and HERO-2 is a banner")
        self.assertEqual(self.found("feature/SHOP-12-pay")["jira"],
                         [("SHOP-12", "no_jira"), ("SHOP-14", "no_jira"), ("SHOP-15", "no_jira")])
        self.git("config", "agent-recap.jira", "https://tickets.acme.dev/jira/")
        self.assertEqual(self.found("feature/SHOP-12-pay")["jira"][0],
                         ("SHOP-12", "https://tickets.acme.dev/jira/browse/SHOP-12"))
        self.git("config", "agent-recap.jira", "javascript:alert(1)")
        self.assertEqual(self.found("feature/SHOP-12-pay")["jira"][0], ("SHOP-12", "no_jira"))

    def test_a_ticket_link_gives_the_address_for_the_rest(self):
        self.on("SHOP-12-pay", "pay.py", title="Pay, https://evil.example/browse/SHOP-9")
        self.turn("t1", "main", prompt="Do https://acme.atlassian.net/browse/SHOP-3")
        self.assertEqual(self.found("SHOP-12-pay")["jira"], [
            ("SHOP-12", "https://acme.atlassian.net/browse/SHOP-12"),
            ("SHOP-9", "https://acme.atlassian.net/browse/SHOP-9")])


if __name__ == "__main__":
    unittest.main()
