# TVmaze Power Automate export

## Email UI test reports

The Python UI test runner saves each report in the workspace and, when the
OneDrive sync client is available, copies it to `OneDrive\TVmaze` using a unique
`ui_test_report_*.txt` filename. Create an **Automated cloud flow** with these
standard connectors:

1. Use **OneDrive for Business — When a file is created (properties only)**.
   Select the `/TVmaze` folder.
2. Add a **Condition** so only notification reports continue:
   - Left value: the trigger's **Name**.
   - Operator: **starts with**.
   - Right value: `ui_test_report_`.
3. In the **If yes** branch, add **OneDrive for Business — Get file content**
   and select the trigger's **Identifier**.
4. Add **Office 365 Outlook — Send an email (V2)**:
   - **To:** your chosen recipient address (configure privately in Power Automate).
   - **Subject:** `TVmaze UI test results ready`
   - **Body:** `The latest TVmaze UI test report is attached.`
   - **Attachment Name:** the trigger's **Name**
   - **Attachment Content:** the output of **Get file content**
5. Save the flow and run the UI test once. Confirm a successful flow run and
   check the recipient's Inbox.

The app's OneDrive sync directory is selected from the `OneDriveCommercial` or
`OneDrive` environment variable. The watched folder should therefore be
available to the OneDrive desktop client at `OneDrive\TVmaze`. If that folder
does not sync to the same Microsoft 365 account used by Power Automate, the
local report still saves in the workspace, but the email flow will not trigger.
This email flow is separate from the manual TVmaze export flow below.

This guide describes a manual Power Automate flow that searches TVmaze, keeps shows matching **any** of these rules, and saves the results to OneDrive:

- The show is in the Drama genre.
- The show has an average rating of at least 7.0.
- The show language is English.

Each successful run creates a matched-records CSV, a matched-records TXT, and a separate summary TXT. The files are stored in `OneDrive > My files > TVmaze`. A failed run attempts to save an error TXT in that same folder and terminates as failed.

The flow must be created in your Microsoft account; this repository does not have access to your Power Automate tenant or OneDrive.

If you prefer not to configure a flow, use the simpler local Python exporter described in the [project README](../README.md). It creates the same report files for you to upload to OneDrive manually.

## Requirements

- A Power Automate account and a connected OneDrive for Business account.
- The HTTP connector. Your Power Automate plan may require a premium license for this connector.
- Create a `TVmaze` folder in OneDrive (`My files > New > Folder`) before running the flow.

## Create the manual flow

1. In Power Automate, create an **Instant cloud flow** with the **Manually trigger a flow** trigger.
2. Add a required **Text** input named `Search term`.
3. Add a **Compose** action named `Run_stamp` after the trigger. Set its input to:

   ```text
   formatDateTime(utcNow(), 'yyyyMMdd_HHmmss')
   ```

4. Add a **Scope** action named `Try_export`. Put the successful search and export actions below inside this scope.
5. Add an **HTTP** action named `HTTP_TVMaze_Search`:
   - Method: `GET`
   - URI:

     ```text
     https://api.tvmaze.com/search/shows?q=<Search term>
     ```

     Use the trigger's **Search term** dynamic value in place of `<Search term>`. If building the URI with an expression, use:

     ```text
     concat('https://api.tvmaze.com/search/shows?q=', uriComponent(triggerBody()?['text']))
     ```

6. Add **Parse JSON**, rename it `Parse_TVMaze_Search`, and set **Content** to the HTTP action's **Body**. Use the schema in [tvmaze-search.schema.json](./tvmaze-search.schema.json).
7. Add a **Filter array** named `Filter_Matches`:
   - **From:** the body of `Parse_TVMaze_Search`.
   - In advanced mode, match any rule:

     ```text
     @or(
       contains(coalesce(item()?['show']?['genres'], json('[]')), 'Drama'),
       greaterOrEquals(coalesce(item()?['show']?['rating']?['average'], 0), 7),
       equals(toLower(coalesce(item()?['show']?['language'], '')), 'english')
     )
     ```

   This is the only input to the successful CSV and TXT outputs, so nonmatching records are not exported.
8. Add three more **Filter array** actions, all using the `Parse_TVMaze_Search` body as **From**. These provide per-rule counts in the summary; counts can overlap because the main match rule is OR:

   | Action name | Advanced-mode condition |
   | --- | --- |
   | `Filter_Drama_Count` | `@contains(coalesce(item()?['show']?['genres'], json('[]')), 'Drama')` |
   | `Filter_High_Rated_Count` | `@greaterOrEquals(coalesce(item()?['show']?['rating']?['average'], 0), 7)` |
   | `Filter_English_Count` | `@equals(toLower(coalesce(item()?['show']?['language'], '')), 'english')` |

   Keep these conditions aligned with `Filter_Matches` if you later change the business rules.
9. Add a **Select** action named `Select_Matches`:
   - **From:** the body of `Filter_Matches`.
   - Map columns using each result's `show` object:

     | Column | Value |
     | --- | --- |
     | `Name` | `item()?['show']?['name']` |
     | `Language` | `item()?['show']?['language']` |
     | `Rating` | `item()?['show']?['rating']?['average']` |
     | `Genres` | `join(coalesce(item()?['show']?['genres'], json('[]')), ', ')` |
     | `URL` | `item()?['show']?['url']` |

10. Add **Create CSV table**, set **From** to the output of `Select_Matches`, and choose **Custom** columns if you want to control the headers.
11. Create the plain-text results from the same `Select_Matches` output:
    - Initialize a string variable named `TextLines` with a header such as `Name | Language | Rating | Genres | URL`.
    - Add **Apply to each** using the output of `Select_Matches`.
    - Inside it, append the current item's `Name`, `Language`, `Rating`, `Genres`, and `URL` to `TextLines`.
12. Add a **Compose** action named `Summary_report` with this expression:

    ```text
    concat(
      'TVmaze search summary', decodeUriComponent('%0D%0A'),
      'Run time (UTC): ', formatDateTime(utcNow(), 'yyyy-MM-dd HH:mm:ss'), decodeUriComponent('%0D%0A'),
      'Search term: ', triggerBody()?['text'], decodeUriComponent('%0D%0A'),
      'Results received: ', string(length(body('Parse_TVMaze_Search'))), decodeUriComponent('%0D%0A'),
      'Matching records saved: ', string(length(body('Filter_Matches'))), decodeUriComponent('%0D%0A'),
      'Drama matches: ', string(length(body('Filter_Drama_Count'))), decodeUriComponent('%0D%0A'),
      'High-rated (7.0+) matches: ', string(length(body('Filter_High_Rated_Count'))), decodeUriComponent('%0D%0A'),
      'English-language matches: ', string(length(body('Filter_English_Count')))
    )
    ```

13. Add three **OneDrive for Business — Create file** actions inside `Try_export`. Use folder path `/TVmaze` for each:

    | File | File name | File content |
    | --- | --- | --- |
    | Matching records CSV | `concat('tvmaze_matches_', outputs('Run_stamp'), '.csv')` | Output of **Create CSV table** |
    | Matching records TXT | `concat('tvmaze_matches_', outputs('Run_stamp'), '.txt')` | `TextLines` |
    | Summary TXT | `concat('tvmaze_summary_', outputs('Run_stamp'), '.txt')` | Output of `Summary_report` |

## Handle failed requests

1. Add another **Scope** after `Try_export`, named `Catch_failure`.
2. Open **Configure run after** for `Catch_failure`. For `Try_export`, select **has failed** and **has timed out**.
3. Inside `Catch_failure`, add a **Compose** named `Error_details` with:

   ```text
   concat(
     'TVmaze request or export failed.', decodeUriComponent('%0D%0A'),
     'Search term: ', triggerBody()?['text'], decodeUriComponent('%0D%0A'),
     'HTTP status: ', string(coalesce(actions('HTTP_TVMaze_Search')?['outputs']?['statusCode'], 'unavailable')), decodeUriComponent('%0D%0A'),
     'Details: ', coalesce(actions('HTTP_TVMaze_Search')?['error']?['message'], 'Inspect the failed action in this flow run''s history.')
   )
   ```

4. Add a OneDrive **Create file** action in `Catch_failure`:
   - Folder path: `/TVmaze`
   - File name: `concat('tvmaze_error_', outputs('Run_stamp'), '.txt')`
   - File content: output of `Error_details`.
5. Add a **Terminate** action after the error file action. Set **Status** to `Failed`, **Code** to `TVMAZE_EXPORT_FAILED`, and **Message** to `TVmaze request or export failed; see the error report and flow run history.`

The catch scope handles HTTP failures/timeouts and later processing errors, such as an unexpected response that cannot be parsed. If OneDrive itself is unavailable, the error file may not be writable; the flow will still fail, and its **Run history** will show the failed action. If an export action fails after another file was already created, the run may leave partial output files; use the run history to identify which files were successfully written.

## Find the reports

After a successful run, open OneDrive in a browser or the OneDrive app and go to **My files > TVmaze**. Each run uses a timestamp in its filenames, for example:

- `tvmaze_matches_20250218_143000.csv`
- `tvmaze_matches_20250218_143000.txt`
- `tvmaze_summary_20250218_143000.txt`

For a failed run, look for `tvmaze_error_<timestamp>.txt` in the same folder. You can also inspect the run's status and action details in **Power Automate > My flows > [your flow] > Run history**.

## Notes

- The flow runs only when you start it manually; no schedule is configured.
- The TVmaze search endpoint searches show names and returns its matching search results, not the complete TVmaze catalog.
- Each category count in the summary is independent; a show that matches multiple rules appears in multiple category counts but only once in the exported matching records.
