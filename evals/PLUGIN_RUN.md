# Rules from Anthropic's code-modernization plugin

`plugin_rules.json` is the plugin's `rules_result.json`, unchanged.

| | |
|---|---|
| Date | 26 December 2026 |
| Plugin | code-modernization 1.2.0, Standard depth, session model `claude-opus-5-6` |
| Input | The 15 catalogue units, 1,059 lines, without the tables, views and functions they call |
| Agents | 35, limit 55. One run, no failed agents |
| Rules | 19 confirmed by the plugin's referees, 0 rejected. 6 with high confidence, 13 with medium |
| Defects | The plugin itself noted a suspected defect in 13 rules |
| Units that no rule cites | `paymentAllocated` |

**Read this before comparing.** The plugin did not see the called functions and views, and some shell commands were
refused during the run, so its agents relied on the reading and searching tools. Its referees read code and run
nothing. No rule here has been run by Vouch yet, so nothing in this file says how many are right.
