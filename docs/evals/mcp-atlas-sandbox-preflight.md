# MCP-Atlas sandbox 预检报告

- taskset: `data/mcp_atlas/taskset.jsonl`
- sandbox: `http://localhost:1984`
- 在线 server: **20**
- `/list-tools` 工具数: **138**
- 数据集工具数: **220**
- 工具名精确/唯一映射: **93**
- 无法映射的工具: **127**
- 可运行任务（官方口径：Oracle server 在线）: **89 / 500**
- 严格可运行（题目允许的工具全部存在）: **30 / 500**
- 可运行但缺部分非 Oracle 工具: **59** 条（会记录，不跳过）

## 在线 server

`arxiv`, `calculator`, `cli-mcp-server`, `clinicaltrialsgov-mcp-server`, `context7`, `ddg-search`, `desktop-commander`, `fetch`, `filesystem`, `git`, `mcp-code-executor`, `mcp-server-code-runner`, `memory`, `met-museum`, `open-library`, `osm-mcp-server`, `pubmed`, `weather`, `whois`, `wikipedia`

## 数据集 server 分布

| server | 出现工具数 |
|---|---|
| github | 26 |
| twelvedata | 14 |
| anili | 12 |
| osm-mcp-server | 12 |
| desktop-commander | 12 |
| notion | 11 |
| filesystem | 10 |
| mongodb | 10 |
| wikipedia | 9 |
| weather-data | 9 |
| f1-mcp-server | 8 |
| google-maps | 7 |
| weather | 6 |
| git | 6 |
| open-library | 6 |
| slack | 5 |
| airtable | 5 |
| whois | 4 |
| pubmed | 4 |
| mcp-code-executor | 4 |
| national-parks | 4 |
| clinicaltrialsgov-mcp-server | 4 |
| oxylabs | 3 |
| met-museum | 3 |
| memory | 3 |
| rijksmuseum-server | 3 |
| balldontlie | 2 |
| arxiv | 2 |
| lara-translate | 2 |
| cli-mcp-server | 2 |
| context7 | 2 |
| ddg-search | 2 |
| e2b-server | 1 |
| alchemy | 1 |
| brave-search | 1 |
| exa | 1 |
| google-workspace | 1 |
| mcp-server-code-runner | 1 |
| fetch | 1 |
| calculator | 1 |

## 无法映射的工具

| 工具名 | 建议 |
|---|---|
| `airtable_get_record` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `airtable_list_bases` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `airtable_list_records` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `airtable_list_tables` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `airtable_search_records` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `alchemy_fetchTokenPriceHistoryBySymbol` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_get_anime` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_get_character` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_get_genres` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_get_manga` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_get_media_tags` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_get_staff` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_get_studio` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_search_anime` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_search_character` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_search_manga` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_search_staff` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `anili_search_studio` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `balldontlie_get_games` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `balldontlie_get_teams` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `brave-search_brave_web_search` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `clinicaltrialsgov-mcp-server_clinicaltrials_search_studies` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `e2b-server_run_code` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `exa_web_search_exa` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `f1-mcp-server_analyze_driver_performance` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `f1-mcp-server_compare_drivers` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `f1-mcp-server_get_championship_standings` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `f1-mcp-server_get_driver_info` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `f1-mcp-server_get_event_info` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `f1-mcp-server_get_event_schedule` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `f1-mcp-server_get_session_results` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `f1-mcp-server_get_telemetry` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_add_issue_comment` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_create_issue` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_create_or_update_file` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_create_repository` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_commit` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_file_contents` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_issue` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_issue_comments` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_pull_request` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_pull_request_comments` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_pull_request_files` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_pull_request_review_comments` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_pull_request_status` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_repository` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_get_tag` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_list_branches` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_list_commits` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_list_issues` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_list_pull_requests` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_list_tags` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_push_files` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_search_code` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_search_issues` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_search_repositories` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_search_users` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `github_update_issue` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `google-maps_maps_directions` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `google-maps_maps_distance_matrix` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `google-maps_maps_elevation` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `google-maps_maps_geocode` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `google-maps_maps_place_details` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `google-maps_maps_reverse_geocode` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `google-maps_maps_search_places` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `google-workspace_list_events` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `lara-translate_list_languages` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `lara-translate_translate` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `mongodb_aggregate` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `mongodb_collection-indexes` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `mongodb_collection-schema` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `mongodb_collection-storage-size` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `mongodb_count` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `mongodb_db-stats` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `mongodb_explain` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `mongodb_find` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `mongodb_list-collections` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `mongodb_list-databases` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `national-parks_findParks` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `national-parks_getCampgrounds` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `national-parks_getParkDetails` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `national-parks_getVisitorCenters` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-get-block-children` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-get-self` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-get-user` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-get-users` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-post-database-query` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-post-search` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-retrieve-a-block` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-retrieve-a-comment` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-retrieve-a-database` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-retrieve-a-page` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `notion_API-retrieve-a-page-property` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `oxylabs_amazon_search_scraper` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `oxylabs_google_search_scraper` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `oxylabs_universal_scraper` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `rijksmuseum-server_get_artist_timeline` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `rijksmuseum-server_get_artwork_details` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `rijksmuseum-server_search_artwork` | 检查 sandbox 是否返回同名工具 / 补 alias |
| `slack_channels_list` | 检查 sandbox 是否返回同名工具 / 补 alias |
| ... | 其余 27 个省略 |

## 可运行但缺非 Oracle 工具

| task | 缺失的 enabled 工具/ server（不阻塞） |
|---|---|
| `68a398aa2f58036e8d45ede8` | mongodb (server offline), mongodb_list-collections, mongodb_list-databases, mongodb_collection-schema, mongodb_collection-indexes |
| `6897a6002b64a8c831efa2f6` | twelvedata (server offline), weather-data (server offline), twelvedata_GetTimeSeries, twelvedata_GetTimeSeriesRsi, twelvedata_GetSymbolSearch, twelvedata_GetTimeSeriesSma, twelvedata_GetForexPairs, weather-data_weather_astronomy |
| `6896416f7b30e5d8ccd7c8f7` | twelvedata (server offline), twelvedata_GetTimeSeries, twelvedata_GetTimeSeriesRsi |
| `688ba1b3e95696e72dd93e8d` | airtable (server offline), e2b-server (server offline), github (server offline), airtable_get_record, e2b-server_run_code, github_search_repositories, github_search_code, github_search_users |
| `68993ef3cf3e953b8ab83fd5` | google-maps (server offline), twelvedata (server offline), weather-data (server offline), twelvedata_GetTimeSeriesMacd, google-maps_maps_geocode, google-maps_maps_search_places, google-maps_maps_elevation, google-maps_maps_distance_matrix |
| `689af4e653c3905e7b5b25b8` | alchemy (server offline), balldontlie (server offline), balldontlie_get_teams, balldontlie_get_games, alchemy_fetchTokenPriceHistoryBySymbol |
| `6888e207a34beb25cfedda6a` | f1-mcp-server (server offline), lara-translate (server offline), lara-translate_translate, lara-translate_list_languages, f1-mcp-server_get_event_schedule, f1-mcp-server_get_event_info, f1-mcp-server_get_driver_info, f1-mcp-server_get_session_results |
| `6896416f7b30e5d8ccd7c8e2` | github (server offline), github_search_repositories, github_search_code, github_search_users |
| `6896416f7b30e5d8ccd7c8c2` | f1-mcp-server (server offline), weather-data (server offline), f1-mcp-server_get_event_schedule, f1-mcp-server_get_event_info, f1-mcp-server_get_session_results, f1-mcp-server_get_driver_info, f1-mcp-server_analyze_driver_performance, f1-mcp-server_compare_drivers |
| `6888e207a34beb25cfedda46` | github (server offline), github_create_or_update_file, github_create_repository, github_push_files, github_create_issue |
| `68993ef3cf3e953b8ab83f90` | github (server offline), google-maps (server offline), rijksmuseum-server (server offline), weather-data (server offline), google-maps_maps_search_places, google-maps_maps_place_details, github_search_code, github_search_users |
| `6888e207a34beb25cfedda3b` | lara-translate (server offline), notion (server offline), lara-translate_list_languages, lara-translate_translate, notion_API-get-user, notion_API-get-users, notion_API-post-database-query, notion_API-get-self |
| `689f4d693e212e8ef3390736` | e2b-server (server offline), github (server offline), github_search_repositories, e2b-server_run_code |
| `68993ef3cf3e953b8ab83fdb` | google-maps (server offline), google-maps_maps_reverse_geocode, google-maps_maps_search_places, google-maps_maps_place_details, google-maps_maps_distance_matrix, google-maps_maps_directions |
| `68940d8355faa0b720f0b485` | github (server offline), github_search_repositories, github_search_code, github_search_users, github_get_issue, github_search_issues |
| `686d2c79e1db37ea23ddda15` | google-workspace (server offline), notion (server offline), oxylabs (server offline), oxylabs_google_search_scraper, notion_API-post-database-query, notion_API-post-search, notion_API-retrieve-a-page-property, google-workspace_list_events |
| `6897a6002b64a8c831efa301` | github (server offline), github_search_repositories, github_search_code, github_search_users, github_get_issue, github_search_issues, github_list_issues |
| `689cd6f8522029b7ad7b1fe8` | oxylabs (server offline), oxylabs_universal_scraper |
| `688ba1b3e95696e72dd93ea2` | airtable (server offline), airtable_get_record |
| `6896416f7b30e5d8ccd7c8be` | github (server offline), github_search_repositories, github_search_code, github_search_users, github_get_issue, github_search_issues, github_list_issues, github_get_issue_comments |
| `689bd255c0422b257e7dfcdc` | github (server offline), github_search_repositories, github_search_code, github_search_users, github_get_issue, github_search_issues, github_list_issues, github_get_repository |
| `68a398aa2f58036e8d45ee28` | github (server offline), mongodb (server offline), twelvedata (server offline), twelvedata_GetTimeSeries, twelvedata_GetTimeSeriesRsi, twelvedata_GetTimeSeriesMacd, mongodb_list-collections, mongodb_list-databases |
| `68a398aa2f58036e8d45edee` | twelvedata (server offline), twelvedata_GetTimeSeriesMacd, twelvedata_GetTimeSeriesBBands, twelvedata_GetSymbolSearch, twelvedata_GetTimeSeriesEma, twelvedata_GetCryptocurrencies, twelvedata_GetTimeSeriesRsi, twelvedata_GetTimeSeries |
| `68993ef3cf3e953b8ab83fa0` | google-maps (server offline), google-maps_maps_distance_matrix, google-maps_maps_place_details, google-maps_maps_search_places, google-maps_maps_reverse_geocode, google-maps_maps_geocode |
| `6897a6002b64a8c831efa30c` | f1-mcp-server (server offline), f1-mcp-server_get_event_info, f1-mcp-server_get_event_schedule, f1-mcp-server_get_session_results, f1-mcp-server_get_driver_info, f1-mcp-server_analyze_driver_performance, f1-mcp-server_compare_drivers, f1-mcp-server_get_telemetry |
| `689f4d693e212e8ef339073f` | notion (server offline), notion_API-get-user, notion_API-get-users, notion_API-get-self, notion_API-post-database-query |
| `68993ef3cf3e953b8ab83fbb` | rijksmuseum-server (server offline), rijksmuseum-server_search_artwork, rijksmuseum-server_get_artwork_details |
| `689bd255c0422b257e7dfcc5` | airtable (server offline), airtable_list_bases |
| `68993ef3cf3e953b8ab83fd8` | f1-mcp-server (server offline), f1-mcp-server_get_event_schedule, f1-mcp-server_get_event_info, f1-mcp-server_get_session_results, f1-mcp-server_get_driver_info, f1-mcp-server_analyze_driver_performance |
| `6896416f7b30e5d8ccd7c909` | rijksmuseum-server (server offline), rijksmuseum-server_get_artist_timeline |
| `689cd6f8522029b7ad7b2015` | oxylabs (server offline), oxylabs_universal_scraper |
| `689bd255c0422b257e7dfcfd` | github (server offline), github_list_commits, github_search_repositories, github_search_code |
| `68993ef3cf3e953b8ab83fbc` | google-maps (server offline), google-workspace (server offline), rijksmuseum-server (server offline), weather-data (server offline), rijksmuseum-server_search_artwork, rijksmuseum-server_get_artwork_details, weather-data_weather_astronomy, google-workspace_list_events |
| `689af4e653c3905e7b5b25ca` | oxylabs (server offline), rijksmuseum-server (server offline), oxylabs_google_search_scraper, oxylabs_amazon_search_scraper, rijksmuseum-server_search_artwork, rijksmuseum-server_get_artwork_details |
| `689cd6f8522029b7ad7b2016` | alchemy (server offline), notion (server offline), slack (server offline), weather-data (server offline), notion_API-post-database-query, notion_API-post-search, slack_channels_list, slack_conversations_search_messages |
| `6897a6002b64a8c831efa314` | f1-mcp-server (server offline), github (server offline), weather-data (server offline), weather-data_weather_history, f1-mcp-server_get_event_schedule, github_search_repositories |
| `6897a6002b64a8c831efa338` | google-maps (server offline), google-workspace (server offline), google-maps_maps_geocode, google-maps_maps_reverse_geocode, google-maps_maps_search_places, google-maps_maps_place_details, google-maps_maps_distance_matrix, google-maps_maps_elevation |
| `689cd6f8522029b7ad7b2007` | notion (server offline), oxylabs (server offline), slack (server offline), weather-data (server offline), slack_channels_list, slack_conversations_add_message, oxylabs_universal_scraper, oxylabs_google_search_scraper |
| `689e0b1d9c8e2ac413c1f201` | national-parks (server offline), national-parks_findParks, national-parks_getCampgrounds, national-parks_getVisitorCenters, national-parks_getParkDetails |
| `688fb11183792b921381bd36` | e2b-server (server offline), github (server offline), mongodb (server offline), mongodb_list-collections, mongodb_collection-schema, mongodb_find, e2b-server_run_code, github_search_repositories |
| `6884fb199c7308aa9d1185d8` | alchemy (server offline), balldontlie (server offline), brave-search (server offline), google-workspace (server offline), brave-search_brave_web_search, google-workspace_list_events, alchemy_fetchTokenPriceHistoryBySymbol, balldontlie_get_teams |
| `68993ef3cf3e953b8ab83fcd` | google-maps (server offline), google-maps_maps_geocode, google-maps_maps_reverse_geocode, google-maps_maps_search_places, google-maps_maps_place_details |
| `6896416f7b30e5d8ccd7c8c7` | rijksmuseum-server (server offline), twelvedata (server offline), rijksmuseum-server_search_artwork, rijksmuseum-server_get_artwork_details, twelvedata_GetTimeSeries, twelvedata_GetTimeSeriesRsi |
| `6896416f7b30e5d8ccd7c8d6` | github (server offline), github_get_issue, github_search_issues, github_list_issues |
| `689f4d693e212e8ef33906e5` | github (server offline), github_list_issues, github_get_issue_comments, github_get_repository, github_get_commit, github_list_commits, github_list_branches |
| `689bd255c0422b257e7dfcb0` | exa (server offline), github (server offline), rijksmuseum-server (server offline), exa_web_search_exa, rijksmuseum-server_search_artwork, rijksmuseum-server_get_artwork_details, github_search_repositories, github_search_code |
| `68952adeba1c2ad4e6a5db7d` | airtable (server offline), github (server offline), github_search_repositories, github_search_users, github_search_issues, airtable_list_bases, airtable_list_tables, airtable_list_records |
| `68940d8355faa0b720f0b4a9` | national-parks (server offline), national-parks_getParkDetails, national-parks_findParks, national-parks_getVisitorCenters, national-parks_getCampgrounds |
| `689a373e148a49f91233dfca` | brave-search (server offline), e2b-server (server offline), brave-search_brave_web_search, e2b-server_run_code |
| `6890e7fd2516f66b0a628e82` | national-parks (server offline), weather-data (server offline), weather-data_weather_history, weather-data_weather_astronomy, national-parks_findParks, national-parks_getParkDetails |
| `689bd255c0422b257e7dfce2` | alchemy (server offline), exa (server offline), alchemy_fetchTokenPriceHistoryBySymbol, exa_web_search_exa |
| `689f4d693e212e8ef3390708` | github (server offline), github_search_repositories |
| `6888e207a34beb25cfedda86` | national-parks (server offline), notion (server offline), notion_API-post-database-query, notion_API-post-search, national-parks_findParks, national-parks_getParkDetails |
| `68993ef3cf3e953b8ab83fc4` | f1-mcp-server (server offline), f1-mcp-server_get_event_schedule, f1-mcp-server_get_event_info, f1-mcp-server_get_session_results, f1-mcp-server_get_driver_info, f1-mcp-server_analyze_driver_performance |
| `6890e7fd2516f66b0a628e5f` | exa (server offline), github (server offline), weather-data (server offline), exa_web_search_exa, github_search_repositories, github_search_code, github_search_users, github_get_issue |
| `68925f01db31fe35560e3e8c` | exa (server offline), google-maps (server offline), rijksmuseum-server (server offline), exa_web_search_exa, google-maps_maps_geocode, google-maps_maps_search_places, google-maps_maps_directions, google-maps_maps_distance_matrix |
| `68993ef3cf3e953b8ab83f88` | github (server offline), github_search_repositories, github_search_code, github_search_users, github_get_issue, github_search_issues, github_list_issues, github_get_issue_comments |
| `68993ef3cf3e953b8ab83fca` | github (server offline), github_search_repositories, github_get_commit, github_list_commits |
| `68a398aa2f58036e8d45ee00` | github (server offline), google-workspace (server offline), google-workspace_list_events, github_search_repositories, github_search_code, github_search_users, github_search_issues, github_get_issue |

处理方式：官方口径只看 Oracle 轨迹需要的 server。
这些任务仍可运行，但 Agent 看到的工具会比数据集 `ENABLED_TOOLS` 少；评测结果里会记录 `missing_enabled_tools`，不静默丢弃。

## 被跳过的任务

| task | 缺 Oracle server | 缺 Oracle 工具 |
|---|---|---|
| `689f4d693e212e8ef3390731` | github | github_search_repositories, github_get_repository |
| `688a441c1a0d2e5c93853e76` | lara-translate | lara-translate_translate |
| `68925f01db31fe35560e3e97` | airtable, exa | exa_web_search_exa, airtable_list_bases, airtable_list_tables, airtable_search_records, exa_web_search_exa |
| `689bd255c0422b257e7dfcf4` | airtable | airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records |
| `68925f01db31fe35560e3e9f` | google-maps | google-maps_maps_distance_matrix |
| `68993ef3cf3e953b8ab83fa3` | google-workspace | google-workspace_list_events |
| `689cd6f8522029b7ad7b200a` | notion, oxylabs | oxylabs_google_search_scraper, notion_API-post-search, notion_API-post-database-query, notion_API-post-database-query |
| `6896416f7b30e5d8ccd7c901` | google-maps | google-maps_maps_distance_matrix, google-maps_maps_distance_matrix |
| `689bd255c0422b257e7dfcc1` | alchemy, google-workspace | google-workspace_list_events, alchemy_fetchTokenPriceHistoryBySymbol, alchemy_fetchTokenPriceHistoryBySymbol |
| `6887c6d4614f06dc73af243e` | notion | notion_API-post-search, notion_API-post-database-query |
| `689bd255c0422b257e7dfcbb` | airtable, exa | exa_web_search_exa, airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records |
| `689bd255c0422b257e7dfcc4` | alchemy, exa, slack | slack_channels_list, slack_conversations_history, exa_web_search_exa, exa_web_search_exa, alchemy_fetchTokenPriceHistoryBySymbol |
| `689e0b1d9c8e2ac413c1f211` | alchemy | alchemy_fetchTokenPriceHistoryBySymbol, alchemy_fetchTokenPriceHistoryBySymbol |
| `689a373e148a49f91233dfe4` | brave-search, national-parks | national-parks_findParks, national-parks_getParkDetails, brave-search_brave_web_search |
| `6886306b5ed4da6b2c381189` | brave-search, notion | brave-search_brave_web_search, notion_API-post-search, notion_API-post-database-query |
| `6896416f7b30e5d8ccd7c8f0` | google-maps, google-workspace | google-workspace_list_events, google-maps_maps_search_places, google-maps_maps_search_places, google-maps_maps_distance_matrix |
| `689cd6f8522029b7ad7b1fe7` | national-parks | national-parks_findParks, national-parks_getParkDetails, national-parks_findParks, national-parks_getParkDetails |
| `689cd6f8522029b7ad7b1fe5` | lara-translate | lara-translate_list_languages, lara-translate_translate |
| `689a373e148a49f91233e021` | brave-search, mongodb | brave-search_brave_web_search, mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_find |
| `689af4e653c3905e7b5b258e` | brave-search, national-parks, weather-data | brave-search_brave_web_search, national-parks_findParks, national-parks_getVisitorCenters, weather-data_weather_history |
| `68940d8355faa0b720f0b4b4` | airtable | airtable_list_bases, airtable_list_tables, airtable_search_records |
| `689f4d693e212e8ef3390707` | alchemy, e2b-server | alchemy_fetchTokenPriceHistoryBySymbol, alchemy_fetchTokenPriceHistoryBySymbol, e2b-server_run_code |
| `689f4d693e212e8ef3390720` | alchemy, national-parks | alchemy_fetchTokenPriceHistoryBySymbol, national-parks_findParks, national-parks_findParks |
| `6880e844943a73a8c5e412c3` | lara-translate, oxylabs | oxylabs_google_search_scraper, oxylabs_universal_scraper, oxylabs_google_search_scraper, lara-translate_translate |
| `689a373e148a49f91233dff0` | brave-search, mongodb | brave-search_brave_web_search, mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_find |
| `68824c643e6ff020bc33994b` | notion, oxylabs | oxylabs_google_search_scraper, oxylabs_google_search_scraper, notion_API-post-search, notion_API-post-database-query |
| `68834223448b8fe04df2a592` | notion, oxylabs | oxylabs_google_search_scraper, notion_API-post-search, notion_API-post-database-query |
| `68940d8355faa0b720f0b499` | airtable | airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records, airtable_search_records |
| `689bd255c0422b257e7dfcad` | airtable | airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records |
| `689bd255c0422b257e7dfcb5` | airtable, e2b-server, weather-data | airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records, e2b-server_run_code |
| `689a373e148a49f91233dfd3` | brave-search, mongodb | brave-search_brave_web_search, mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_find |
| `68925f01db31fe35560e3ea2` | exa | exa_web_search_exa, exa_web_search_exa |
| `689cd6f8522029b7ad7b202f` | lara-translate | lara-translate_list_languages, lara-translate_translate |
| `689a373e148a49f91233dfce` | national-parks | national-parks_findParks, national-parks_getParkDetails |
| `689bd255c0422b257e7dfcbc` | airtable, national-parks | airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records, national-parks_findParks |
| `6897a6002b64a8c831efa336` | google-maps | google-maps_maps_geocode |
| `689f4d693e212e8ef339072a` | github | github_search_repositories, github_list_commits |
| `689cd6f8522029b7ad7b202a` | national-parks, oxylabs, weather-data | oxylabs_google_search_scraper, national-parks_findParks, weather-data_weather_astronomy, weather-data_weather_astronomy |
| `688fb11183792b921381bd38` | mongodb | mongodb_list-databases, mongodb_list-collections, mongodb_find |
| `6886306b5ed4da6b2c38117c` | brave-search, google-workspace | brave-search_brave_web_search, brave-search_brave_web_search, google-workspace_list_events |
| `68925f01db31fe35560e3e85` | airtable, exa | airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records, airtable_search_records |
| `689af4e653c3905e7b5b2581` | airtable, brave-search, slack | slack_channels_list, slack_conversations_history, brave-search_brave_web_search, airtable_list_bases, airtable_list_tables |
| `689af4e653c3905e7b5b25c2` | airtable, exa | exa_web_search_exa, airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records |
| `689a373e148a49f91233dfd6` | brave-search | brave-search_brave_web_search |
| `689bd255c0422b257e7dfcca` | alchemy, exa, lara-translate | lara-translate_list_languages, lara-translate_translate, exa_web_search_exa, alchemy_fetchTokenPriceHistoryBySymbol, alchemy_fetchTokenPriceHistoryBySymbol |
| `689af4e653c3905e7b5b2596` | airtable, exa | exa_web_search_exa, airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records |
| `68952adeba1c2ad4e6a5db6e` | airtable | airtable_list_bases, airtable_list_tables, airtable_search_records |
| `689e0b1d9c8e2ac413c1f257` | notion | notion_API-get-users |
| `689f4d693e212e8ef339071d` | github, oxylabs | oxylabs_google_search_scraper, github_get_pull_request, oxylabs_universal_scraper |
| `689cd6f8522029b7ad7b2014` | slack | slack_channels_list, slack_conversations_search_messages |
| `68a398aa2f58036e8d45eddf` | github | github_search_repositories, github_list_commits, github_get_commit |
| `68925f01db31fe35560e3ec1` | airtable, exa | exa_web_search_exa, airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records |
| `689e0b1d9c8e2ac413c1f214` | notion | notion_API-post-search, notion_API-post-database-query |
| `68925f01db31fe35560e3ec2` | exa, google-maps | exa_web_search_exa, exa_web_search_exa, google-maps_maps_geocode, google-maps_maps_elevation, exa_web_search_exa |
| `68925f01db31fe35560e3eb1` | exa, mongodb | exa_web_search_exa, mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_aggregate |
| `689bd255c0422b257e7dfcb9` | national-parks | national-parks_findParks, national-parks_getVisitorCenters |
| `689cd6f8522029b7ad7b1fe1` | alchemy | alchemy_fetchTokenPriceHistoryBySymbol |
| `68993ef3cf3e953b8ab83fb1` | google-maps, twelvedata | google-maps_maps_geocode, google-maps_maps_elevation, twelvedata_GetTimeSeries |
| `689bd255c0422b257e7dfcf7` | exa, national-parks | exa_web_search_exa, national-parks_findParks, national-parks_getVisitorCenters |
| `689bd255c0422b257e7dfcde` | google-workspace | google-workspace_list_events |
| `689a373e148a49f91233e023` | alchemy, brave-search | brave-search_brave_web_search, alchemy_fetchTokenPriceHistoryBySymbol, brave-search_brave_web_search, alchemy_fetchTokenPriceHistoryBySymbol |
| `68a398aa2f58036e8d45edda` | github, mongodb | mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_find, github_search_repositories |
| `689a373e148a49f91233e018` | mongodb | mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_aggregate |
| `689cd6f8522029b7ad7b1ffd` | e2b-server | e2b-server_run_code, e2b-server_run_code, e2b-server_run_code |
| `689cd6f8522029b7ad7b1fe6` | oxylabs | oxylabs_google_search_scraper, oxylabs_google_search_scraper |
| `689e0b1d9c8e2ac413c1f21b` | lara-translate | lara-translate_list_languages, lara-translate_translate |
| `68993ef3cf3e953b8ab83fbd` | google-workspace | google-workspace_list_events, google-workspace_list_events |
| `689bd255c0422b257e7dfccf` | slack | slack_channels_list, slack_conversations_history |
| `686d2c79e1db37ea23ddd9f5` | alchemy | alchemy_fetchTokenPriceHistoryBySymbol |
| `688ba1b3e95696e72dd93ebb` | exa | exa_web_search_exa, exa_web_search_exa |
| `6866d4d2eea665b355a8f8ab` | oxylabs, twelvedata | oxylabs_google_search_scraper, oxylabs_google_search_scraper, twelvedata_GetTimeSeries, twelvedata_GetTimeSeries |
| `689af4e653c3905e7b5b259a` | alchemy | alchemy_fetchTokenPriceHistoryBySymbol |
| `689e0b1d9c8e2ac413c1f208` | lara-translate | lara-translate_list_languages, lara-translate_translate |
| `689cd6f8522029b7ad7b1fdd` | notion | notion_API-post-search, notion_API-post-database-query |
| `68a398aa2f58036e8d45ede0` | mongodb, twelvedata | mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_find, twelvedata_GetTimeSeries |
| `689a373e148a49f91233e00d` | alchemy, brave-search, google-workspace | google-workspace_list_events, brave-search_brave_web_search, alchemy_fetchTokenPriceHistoryBySymbol |
| `689af4e653c3905e7b5b257f` | airtable, brave-search | brave-search_brave_web_search, airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records |
| `68940d8355faa0b720f0b4b2` | airtable | airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records, airtable_search_records |
| `68a398aa2f58036e8d45edcf` | mongodb | mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_collection-schema, mongodb_aggregate |
| `68a398aa2f58036e8d45edf7` | google-workspace | google-workspace_list_events |
| `6880e844943a73a8c5e412c1` | alchemy, brave-search | brave-search_brave_web_search, alchemy_fetchTokenPriceHistoryBySymbol, alchemy_fetchTokenPriceHistoryBySymbol |
| `6896416f7b30e5d8ccd7c8f8` | twelvedata, weather-data | weather-data_weather_history, twelvedata_GetTimeSeries |
| `68993ef3cf3e953b8ab83fd2` | github | github_search_repositories, github_search_issues |
| `68952adeba1c2ad4e6a5db79` | airtable | airtable_list_bases, airtable_list_tables, airtable_search_records |
| `6886306b5ed4da6b2c381170` | brave-search, lara-translate, twelvedata | brave-search_brave_web_search, twelvedata_GetTimeSeries, lara-translate_translate |
| `688a441c1a0d2e5c93853e5a` | lara-translate | lara-translate_list_languages, lara-translate_translate |
| `6897a6002b64a8c831efa312` | google-maps | google-maps_maps_geocode, google-maps_maps_distance_matrix |
| `68a398aa2f58036e8d45ee19` | twelvedata | twelvedata_GetTimeSeries, twelvedata_GetTimeSeriesMacd |
| `68993ef3cf3e953b8ab83fb0` | twelvedata | twelvedata_GetTimeSeries |
| `68a398aa2f58036e8d45edfd` | mongodb | mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_find |
| `688ba1b3e95696e72dd93e9c` | airtable, e2b-server, exa | exa_web_search_exa, airtable_list_bases, airtable_list_tables, airtable_list_records, airtable_search_records |
| `689e0b1d9c8e2ac413c1f248` | alchemy, national-parks, oxylabs | oxylabs_google_search_scraper, oxylabs_google_search_scraper, alchemy_fetchTokenPriceHistoryBySymbol, national-parks_findParks |
| `68952adeba1c2ad4e6a5db36` | airtable | airtable_list_bases, airtable_list_tables, airtable_search_records |
| `6888e207a34beb25cfedda95` | notion | notion_API-post-search, notion_API-post-database-query, notion_API-post-database-query |
| `689cd6f8522029b7ad7b2008` | lara-translate, oxylabs, slack | slack_channels_list, slack_conversations_history, lara-translate_list_languages, lara-translate_translate, oxylabs_google_search_scraper |
| `689a373e148a49f91233e000` | mongodb | mongodb_list-databases, mongodb_list-collections, mongodb_find |
| `689a373e148a49f91233dfcb` | brave-search, mongodb | mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_aggregate, brave-search_brave_web_search |
| `689f4d693e212e8ef3390748` | github, oxylabs, weather-data | oxylabs_google_search_scraper, oxylabs_google_search_scraper, github_search_repositories, weather-data_weather_astronomy |
| `68824c643e6ff020bc33990b` | notion, oxylabs | oxylabs_google_search_scraper, notion_API-post-search, notion_API-post-database-query |
| `689a373e148a49f91233e00c` | brave-search, mongodb | brave-search_brave_web_search, mongodb_list-databases, mongodb_list-collections, mongodb_collection-schema, mongodb_collection-schema |
| ... | 其余 311 条省略 |

## 口径

- 可运行 = **Oracle 轨迹需要的 server 在线** 且 **Oracle 工具名可映射**（官方口径）。
- 严格可运行 = 题目 `ENABLED_TOOLS` 全部存在；这个口径更保守，只作对照。
- `skipped` 不是失败：缺 key/server 的任务不计入成功率分母。
- 缺非 Oracle 工具不阻塞任务，但会在结果里记录 `missing_enabled_tools`；
  `--strict` 下才要求全部工具存在。
