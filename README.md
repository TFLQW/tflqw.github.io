## Welcome to GitHub Pages

You can use the [editor on GitHub](https://github.com/TFLQW/tflqw.github.io/edit/main/README.md) to maintain and preview the content for your website in Markdown files.

Whenever you commit to this repository, GitHub Pages will run [Jekyll](https://jekyllrb.com/) to rebuild the pages in your site, from the content in your Markdown files.

### Markdown

Markdown is a lightweight and easy-to-use syntax for styling your writing. It includes conventions for

```markdown
Syntax highlighted code block

# Header 1
## Header 2
### Header 3

- Bulleted
- List

1. Numbered
2. List

**Bold** and _Italic_ and `Code` text

[Link](url) and ![Image](src)
```

For more details see [Basic writing and formatting syntax](https://docs.github.com/en/github/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax).

### Jekyll Themes

Your Pages site will use the layout and styles from the Jekyll theme you have selected in your [repository settings](https://github.com/TFLQW/tflqw.github.io/settings/pages). The name of this theme is saved in the Jekyll `_config.yml` configuration file.

### Support or Contact

Having trouble with Pages? Check out our [documentation](https://docs.github.com/categories/github-pages-basics/) or [contact support](https://support.github.com/contact) and we’ll help you sort it out.

### Google Scholar citation counts

[P_by_year.html](./P_by_year.html) and [P_by_type.html](./P_by_type.html) show a
`Cited by N` text badge after each paper's *Cite* link. The numbers come from the
Google Scholar profile
[`lNvHzJEAAAAJ`](https://scholar.google.com/citations?user=lNvHzJEAAAAJ), fetched
through [SerpApi's Google Scholar Author API](https://serpapi.com/google-scholar-author-api).
This avoids direct requests to Scholar from GitHub Actions, whose IP addresses
are frequently blocked. The approach follows
[this guide](https://zhuanlan.zhihu.com/p/2022718365395862200).

Counts are refreshed twice daily at 06:17 and 18:17 UTC
(07:17/19:17 Berlin winter, 08:17/20:17 summer) by the
[update-scholar-citations](./.github/workflows/update-scholar-citations.yml)
workflow, which runs
[update_scholar_citations.py](./.github/scripts/update_scholar_citations.py) and
commits the change when a count moves.

1. Register at [SerpApi](https://serpapi.com/) and copy your private API key.
2. In [repository Actions secrets](https://github.com/TFLQW/tflqw.github.io/settings/secrets/actions),
   add a **Repository secret** named `SERPAPI_API_KEY` with that key as its value.
   Do not put the key in source files, commits, or chat messages.
3. Push the workflow and script changes, then open Actions, select
   **Update Google Scholar citation counts**, and click **Run workflow**.

- The workflow uses the existing author ID and updates all ten paper badges on
  both publication pages. It does not require forking a separate repository or
  creating a metadata branch. A total-citation badge cannot replace these
  per-paper counts.
- Each refresh requests up to 100 papers per API call and follows pagination
  when needed. A profile fitting on one page uses about 56–62 calls per month
  on the twice-daily schedule, plus manual runs and any transient retries. Check
  SerpApi's current plan and quota in your dashboard.
- A missing/invalid key, exhausted quota, failed fetch, invalid citation count,
  or unmatched page badge fails the refresh before either page is written.
  Existing citation numbers are kept. Network/server failures retry up to three
  times; authentication and quota failures do not retry. Failed scheduled runs can
  be retried manually after fixing the issue.
- A green refresh means the API was fetched and every badge was verified;
  unchanged counts also count as success. It does not verify the published
  website's deployment. GitHub may delay scheduled runs.
- For a local refresh, set `SERPAPI_API_KEY` in your process environment, then
  run `python .github/scripts/update_scholar_citations.py` (standard library only).
- Tests: `python -B -m unittest discover -s .github/scripts -p 'test_*.py'`.
  Tests mock the API and use no real key or API quota.
