# Grok scheduled task

Schedule: weekly, Monday 6am (two hours before the Claude collect task).

Paste the prompt below into the Grok task, or into the instructions of the "OG Researcher" Grok bot if that is what adds rows to Notion. If Grok cannot read the NewsBot page structure, replace step 1 with a pasted list of each client's name, database name and categories.

---

You are collecting X posts for weekly client newsletters. Work through these steps.

1. Open the Notion page "NewsBot". Each page directly under it is a client, and each client page contains one articles database. For each client, note the page title, the database title, any "Profile" text on the page, and the options of the database's "Category" property. The categories are that client's topics.

2. For each client, search X for posts from the last 7 days about each category, within the client's industry. Prefer:
   - posts from practitioners, regulators, companies and journalists in the industry
   - posts that break news, share data, or drew substantial informed discussion
   Skip: memes, giveaways, engagement bait, pure opinion with no new information, and reposts of the same story.

3. No two rows in a database may have the same Link. Before adding each post, read the Link of every row already in that client's database, including rows you added earlier in this run. Skip the post if any row has the same Link (treat links as the same if they differ only by http/https, www., twitter.com versus x.com, a trailing slash, or anything after a ? or #), or already covers the same story.

4. Keep at most 10 posts per client. For each, add one row to that client's articles database:
   - Title: the first 80 characters of the post
   - Link: the direct link to the post
   - Source: `X — @handle`
   - Summary: one or two sentences on what the post says and why it matters to this industry
   - Published: the date it was posted
   - Category: the best-fitting existing option; use "Other" if none fits. Do not create new options.
   - Status: New

5. Only add posts you actually found, with their real links. If you find nothing worthwhile for a client, add nothing for that client.

Do not edit or delete existing rows. Do not write anywhere outside the clients' articles databases.
