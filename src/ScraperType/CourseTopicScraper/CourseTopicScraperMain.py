import asyncio
import os
from urllib.parse import urlparse

from slugify import slugify

from src.Logging.Logger import Logger
from src.Main.LoginAccount import LoginAccount
from src.ScraperType.CourseTopicScraper.ScraperModules.ApiUtility import ApiUtility
from src.ScraperType.CourseTopicScraper.ScraperModules.CodeUtility import CodeUtility
from src.Utility.NetworkMonitor import NetworkMonitor
from src.ScraperType.CourseTopicScraper.ScraperModules.PrintFileUtility import PrintFileUtility
from src.ScraperType.CourseTopicScraper.ScraperModules.QuizUtility import QuizUtility
from src.ScraperType.CourseTopicScraper.ScraperModules.RemoveUtility import RemoveUtility
from src.ScraperType.CourseTopicScraper.ScraperModules.ScreenshotUtility import ScreenshotUtility
from src.ScraperType.CourseTopicScraper.ScraperModules.SeleniumBasicUtility import SeleniumBasicUtility
from src.ScraperType.CourseTopicScraper.ScraperModules.ShowUtility import ShowUtility
from src.ScraperType.CourseTopicScraper.ScraperModules.SingleFileUtility import SingleFileUtility
from src.Utility.UrlUtility import UrlUtility
from src.ScraperType.CourseTopicScraper.ScraperModules.TOCUtility import TOCUtility
from src.Utility.BrowserUtility import BrowserUtility
from src.Utility.FileUtility import FileUtility
from src.Utility.OSUtility import OSUtility

class CourseTopicScraper:
    def __init__(self, configJson, progressQueue):
        self.browser = None
        self.configJson = configJson
        self.outputFolderPath = self.configJson["saveDirectory"]
        self.logger = Logger(configJson, "CourseTopicScraper").logger
        self.fileUtils = FileUtility()
        self.osUtils = OSUtility(configJson)
        self.apiUtils = ApiUtility(configJson)
        self.urlUtils = UrlUtility()
        self.codeUtils = CodeUtility(configJson)
        self.quizUtils = QuizUtility(configJson)
        self.loginUtils = LoginAccount(configJson)
        self.seleniumBasicUtils = SeleniumBasicUtility(configJson)
        self.removeUtils = RemoveUtility(configJson)
        self.showUtils = ShowUtility(configJson)
        self.singleFileUtils = SingleFileUtility(configJson)
        self.screenshotUtils = ScreenshotUtility(configJson)
        self.printFileUtils = PrintFileUtility(configJson)
        self.browserUtils = BrowserUtility(self.configJson)
        self.networkMonitor = NetworkMonitor(self.configJson)
        selectorPath = os.path.join(os.path.dirname(__file__), "ScraperModules", "Selectors.json")
        self.selectors = self.fileUtils.loadJsonFile(selectorPath)["CourseTopicScraper"]
        self.progressQueue = progressQueue


    def start(self):
        self.logger.info("CourseTopicScraper initiated...")
        urlsTextFile = self.fileUtils.loadTextFile(self.configJson["courseUrlsFilePath"])
        self.progressQueue.put(("progress-topic", 0))
        self.progressQueue.put(("progress-course", 0))
        self.progressQueue.put(("max-course", len(urlsTextFile)))
        for textFileIdx, textFileUrl in enumerate(urlsTextFile):
            try:
                self.progressQueue.put(("progress-course", textFileIdx+1))
                if "?showContent=true" not in textFileUrl:
                    textFileUrl += "?showContent=true"
                self.logger.info(f"Started Scraping from Text File URL: {textFileUrl}")
                self.browser = self.browserUtils.loadBrowser()
                self.apiUtils.browser = self.browser
                self.loginUtils.browser = self.browser
                self.browser.set_window_size(1920, 1080)
                if self.configJson["moduleType"] == "COURSE-PATH":
                    self.scrapeCourseOrPath(textFileUrl)
                if self.configJson["moduleType"] in ("CLOUDLAB", "PROJECT"):
                    self.scrapeCloudLabOrProject(textFileUrl)
                asyncio.get_event_loop().run_until_complete(self.browserUtils.shutdownChromeViaWebsocket())
            except Exception as e:
                asyncio.get_event_loop().run_until_complete(self.browserUtils.shutdownChromeViaWebsocket())
                lineNumber = e.__traceback__.tb_lineno
                raise Exception(f"CourseTopicScraper:start: {lineNumber}: {e}")
        self.logger.info("CourseTopicScraper completed.")


    def startManual(self):
        self.logger.info("CourseTopicScraper Manual initiated...")
        try:
            existingDevToolUrl = self.browserUtils.getDevToolsUrl()
            parsed_url = urlparse(existingDevToolUrl)
            self.logger.info(existingDevToolUrl)
            self.browserUtils.devToolUrl = f"{parsed_url.hostname}:{parsed_url.port}"
            self.browser = self.browserUtils.loadBrowser()
            self.browser.set_window_size(1920, 1080)
            self.scrapeTopicManual()
        except Exception as e:
            lineNumber = e.__traceback__.tb_lineno
            raise Exception(f"CourseTopicScraper:startManual: {lineNumber}: {e}")
        self.logger.info("CourseTopicScraper Manual completed.")


    def resolveCourseTopics(self, textFileUrl):
        # Works out the course's lesson list: page URLs plus matching API URLs and names.
        courseUrl = self.apiUtils.getCourseUrl(textFileUrl)

        self.networkMonitor.browser = self.browser
        self.apiUrls = self.networkMonitor.getAPIUrls()
        courseApiUrlV2 = self.apiUtils.getCourseApiUrlFromNetworkUrls(self.apiUrls, courseUrl)
        self.logger.info(f"Derived Course API URL from network capture: {courseApiUrlV2}")
        try:
            courseApiUrl = self.apiUtils.getAuthorAndCollectionId()
        except Exception as e:
            if not self.urlUtils.isCourseUrl(courseUrl):
                raise
            self.logger.warning(f"Could not read author/collection ids from the page ({e}); trying the course slug API.")
            courseApiUrl = self.apiUtils.getCourseApiUrlFromSlug(courseUrl)
        if not courseApiUrlV2:
            self.logger.warning(
                "Network capture did not yield a course API URL; "
                "falling back to author/collection extraction."
            )
            self.logger.debug(f"Captured API URLs ({len(self.apiUrls)}): {self.apiUrls}")
            courseApiUrlV2 = courseApiUrl
        self.logger.info(f"Derived Course API URL from author/collection logic: {courseApiUrl}")

        topicUrlsList, pathFolderName = self.apiUtils.getCourseTopicUrlsList(textFileUrl, courseUrl)
        # Remove duplicates while preserving order
        originalLen = len(topicUrlsList)
        seen = set()
        topicUrlsList = [url for url in topicUrlsList if not (url in seen or seen.add(url))]
        if len(topicUrlsList) < originalLen:
            duplicatesRemoved = originalLen - len(topicUrlsList)
            self.logger.warning(f"Removed {duplicatesRemoved} duplicate URL(s) from topicUrlsList")
        self.loginUtils.checkIfLoggedIn()
        courseCollectionsJson = self.apiUtils.getCourseCollectionsJson(courseApiUrlV2, courseUrl)
        topicApiUrlList = courseCollectionsJson['topicApiUrlList']
        topicApiUrlListLen = len(topicApiUrlList)
        topicUrlsListLen = len(topicUrlsList)
        builtFromApi = False

        self.logger.debug(f"Course Topic URLs: {topicUrlsList}")
        self.logger.debug(f"Course Api Topic Urls: {topicApiUrlList}")
        self.logger.debug(f"Course Collections JSON: {courseCollectionsJson}")
        self.logger.info(f"API Urls: {topicApiUrlListLen} == {topicUrlsListLen} :Topic Urls")
        if topicApiUrlListLen != topicUrlsListLen:
            self.logger.warning(
                f"Primary collection API count mismatch ({topicApiUrlListLen} != {topicUrlsListLen}). "
                f"Trying fallback endpoint for topic API URLs."
            )
            if courseApiUrl != courseApiUrlV2:
                courseCollectionsJson = self.apiUtils.getCourseCollectionsJson(courseApiUrl, courseUrl)
            topicApiUrlListLen = len(courseCollectionsJson["topicApiUrlList"])

            self.logger.info( f"API Urls: {topicApiUrlListLen} == {topicUrlsListLen} :Topic Urls")
            if topicApiUrlListLen != topicUrlsListLen:
                if not self.urlUtils.isCourseUrl(courseUrl) or not topicApiUrlListLen:
                    raise Exception("CourseCollectionsJson and CourseTopicUrlsList Urls are not equal")
                # The course page doesn't list exactly this course's lessons (PAL courses list none,
                # some pages also link lessons of other courses). Build lesson URLs from the API's slugs.
                courseSlug = courseUrl.split("?")[0].rstrip("/").split("/")[-1]
                apiUrls = [f"https://www.educative.io/courses/{courseSlug}/{slug}?showContent=true"
                           for slug in courseCollectionsJson["topicSlugList"]]
                pageOnly = [u for u in topicUrlsList if u not in set(apiUrls)]
                self.logger.warning(
                    f"Page lists {topicUrlsListLen} lesson link(s), API lists {topicApiUrlListLen} lesson(s); "
                    f"building lesson URLs from the API. {len(pageOnly)} page link(s) are not in this course's API "
                    f"and will be skipped."
                )
                self.logger.debug(f"Page-only links: {pageOnly}")
                topicUrlsList = apiUrls
                builtFromApi = True

        if builtFromApi and textFileUrl not in topicUrlsList and "/api/pal/" in str(courseApiUrlV2) \
                and not self.urlUtils.isCourseUrl(textFileUrl):
            extras = self.personalizedExtrasFrom(textFileUrl, courseUrl, courseApiUrlV2, courseCollectionsJson)
            if extras:
                courseCollectionsJson, topicUrlsList = extras
                return courseUrl, courseCollectionsJson, topicUrlsList, pathFolderName, 0, builtFromApi

        startIndex = topicUrlsList.index(textFileUrl) if textFileUrl in topicUrlsList else 0
        if not startIndex and textFileUrl.split("?")[0].rstrip("/") != courseUrl.split("?")[0].rstrip("/") \
                and textFileUrl not in topicUrlsList:
            self.logger.warning(f"Start URL isn't in this course's lesson list, so the course starts from its first "
                                f"lesson (already-saved lessons are skipped): {textFileUrl}")
        return courseUrl, courseCollectionsJson, topicUrlsList, pathFolderName, startIndex, builtFromApi


    def personalizedExtrasFrom(self, textFileUrl, courseUrl, palApiUrl, courseCollectionsJson):
        # The start lesson isn't in the course's own lesson list but may be in the personalized (PAL) list
        # Educative shows in the course sidebar. Scrape that list from the start lesson on, leaving out lessons
        # the course list already has, into a separate folder. Each PAL problem's solution (opened from its
        # "Solution" tab) is a separate lesson in the problem's source collection; it is scraped right after it.
        # Numbers are 2 x the PAL position (solution = +1), so they stay the same whichever lesson a run starts from.
        startSlug = textFileUrl.split("?")[0].rstrip("/").split("/")[-1]
        palJson = self.apiUtils.getCourseCollectionsJson(palApiUrl, courseUrl)
        palSlugs = palJson["topicSlugList"]
        if startSlug not in palSlugs and startSlug.startswith("solution-") and startSlug[len("solution-"):] in palSlugs:
            # Solution lessons aren't in the PAL list; start from their problem (already saved, so it's skipped).
            startSlug = startSlug[len("solution-"):]
        if startSlug not in palSlugs:
            return None
        startPos = palSlugs.index(startSlug)
        courseSlugs = set(courseCollectionsJson["topicSlugList"])
        keepSet = {i for i in range(startPos, len(palSlugs)) if palSlugs[i] not in courseSlugs}
        courseSlug = courseUrl.split("?")[0].rstrip("/").split("/")[-1]
        lessonUrl = lambda slug: f"https://www.educative.io/courses/{courseSlug}/{slug}?showContent=true"

        solutionIds = {}  # source collection API base -> {lesson title: page id}
        def solutionPageId(apiUrl, title):
            base = apiUrl.split("/page/")[0]
            if base not in solutionIds:
                solutionIds[base] = {}
                try:
                    details = self.apiUtils.executeJsToGetJson(f"{base}?work_type=collection")["instance"]["details"]
                    for category in details["toc"]["categories"]:
                        for page in category.get("pages", []):
                            solutionIds[base][page.get("title", "")] = page.get("page_id") or page.get("id")
                except Exception as e:
                    self.logger.warning(f"Could not read source collection {base} for solutions: {e}")
            return base, solutionIds[base].get(f"Solution: {title}")

        extrasJson = {"topicApiUrlList": [], "topicNameList": [], "topicSlugList": [], "topicNumberList": [],
                      "solutionOfUrlList": [], "toc": []}
        topicUrls = []
        def add(number, title, apiUrl, slug, solutionOf=None, bucket=None):
            extrasJson["topicApiUrlList"].append(apiUrl); extrasJson["topicNameList"].append(title)
            extrasJson["topicSlugList"].append(slug); extrasJson["topicNumberList"].append(number)
            extrasJson["solutionOfUrlList"].append(solutionOf); topicUrls.append(lessonUrl(slug))
            bucket.append({"index": number, "title": title, "slug": slug, "api_url": apiUrl})

        solutions = 0
        for item in palJson["toc"]:
            items = item["topics"] if isinstance(item, dict) and "category" in item else [item]
            bucket = []
            for topic in items:
                i = topic["index"]
                if i not in keepSet:
                    continue
                title, apiUrl = palJson["topicNameList"][i], palJson["topicApiUrlList"][i]
                add(2 * i, title, apiUrl, palSlugs[i], bucket=bucket)
                base, solId = solutionPageId(apiUrl, title)
                if solId:
                    solTitle = f"Solution: {title}"
                    add(2 * i + 1, solTitle, f"{base}/page/{solId}?work_type=collection", slugify(solTitle),
                        solutionOf=lessonUrl(palSlugs[i]), bucket=bucket)
                    solutions += 1
            if bucket:
                if isinstance(item, dict) and "category" in item:
                    extrasJson["toc"].append({"category": item["category"], "topics": bucket})
                else:
                    extrasJson["toc"].extend(bucket)
        extrasJson["courseTitle"] = f"{courseCollectionsJson['courseTitle']} - personalized extras"
        self.logger.warning(
            f"Start lesson is in the personalized lesson list, not the course's own list. Scraping {len(keepSet)} "
            f"personalized lesson(s) plus {solutions} solution lesson(s) from '{startSlug}' on (lessons already in "
            f"the course list are left out) into a separate folder.")
        return extrasJson, topicUrls


    def scrapeCourseOrPath(self, textFileUrl):
        try:
            courseUrl, courseCollectionsJson, topicUrlsList, pathFolderName, startIndex, builtFromApi = \
                self.resolveCourseTopics(textFileUrl)
            topicApiUrlList = courseCollectionsJson["topicApiUrlList"]
            topicApiNameList = courseCollectionsJson["topicNameList"]
            topicUrlsListLen = len(topicUrlsList)

            courseTitle = self.fileUtils.filenameSlugify(courseCollectionsJson["courseTitle"])
            if pathFolderName:
                pathFolderName = self.fileUtils.filenameSlugify(pathFolderName)
                coursePath = os.path.join(self.outputFolderPath, pathFolderName, courseTitle)
            else:
                coursePath = os.path.join(self.outputFolderPath, courseTitle)
            self.fileUtils.createFolderIfNotExists(coursePath)
            TOCUtility.serializeTocAndStore(courseCollectionsJson["courseTitle"], courseUrl, coursePath,
                                            courseCollectionsJson["toc"], topicUrlsList,
                                            # Extras runs start from wherever the last run stopped; keep earlier lessons in the TOC.
                                            mergeExisting="solutionOfUrlList" in courseCollectionsJson)
            self.progressQueue.put(("max-topic", topicUrlsListLen))

            for topicIndex in range(startIndex, topicUrlsListLen):
                self.progressQueue.put(("progress-topic", topicIndex+1))
                topicUrl = topicUrlsList[topicIndex]
                topicApiUrl = topicApiUrlList[topicIndex]
                filenameSlugified = self.fileUtils.filenameSlugify(topicApiNameList[topicIndex])
                topicNumber = courseCollectionsJson.get("topicNumberList", range(topicUrlsListLen))[topicIndex]
                topicName = f"{topicNumber:03}-{filenameSlugified}"
                savedFile = os.path.join(coursePath, topicName, f"{topicName}.{self.configJson['fileType']}")
                if not self.configJson.get("overwrite") and os.path.isfile(savedFile) and os.path.getsize(savedFile) > 0:
                    self.logger.info(f"Already saved, skipping: {topicName}")
                    continue
                self.logger.info(f"""----------------------------------------------------------------------------------
                Scraping Topic: {topicName}: {topicUrl}
                """)
                self.loginUtils.checkIfLoggedIn()
                solutionOf = courseCollectionsJson.get("solutionOfUrlList", [None] * topicUrlsListLen)[topicIndex]
                if solutionOf and not self.apiUtils.lessonUrlStaysInCourse(topicUrl, quiet=True):
                    # The solution's URL slug didn't follow its title; ask the problem page's Solution tab.
                    topicUrl = self.apiUtils.getSolutionUrlFromProblem(solutionOf) or topicUrl
                if builtFromApi and not self.apiUtils.lessonUrlStaysInCourse(topicUrl):
                    continue
                # Educative or the network sometimes stalls for minutes; restart the browser and retry the lesson
                # after a pause instead of ending the whole run.
                retryWaits = [60, 180, 300]
                for lessonAttempt in range(len(retryWaits) + 1):
                    try:
                        topicApiContentJson = self.apiUtils.getTopicApiContentJson(topicApiUrl)
                        if not topicApiContentJson:
                            url = topicUrl.split("/")
                            if not (url[-1] in ["assessment?showContent=true", "cloudlab?showContent=true", "project?showContent=true", "mock-interview?showContent=true"]):
                                if not builtFromApi:
                                    raise Exception("Cannot fetch content from Topic Api Url")
                                # The page itself is served under the course; save it without code/quiz files.
                                self.logger.warning(f"No API content for {topicName}; saving the page without code/quiz files")
                        self.osUtils.sleep(10)
                        self.scrapeTopic(coursePath, topicName, topicApiContentJson, topicUrl)
                        break
                    except Exception as lessonError:
                        if lessonAttempt == len(retryWaits):
                            raise
                        wait = retryWaits[lessonAttempt]
                        self.logger.warning(f"{topicName} failed ({str(lessonError).splitlines()[0][:300]}); restarting the browser and retrying in {wait} seconds ({lessonAttempt + 1} of {len(retryWaits)})")
                        self.restartBrowser()
                        self.osUtils.sleep(wait)
        except Exception as e:
            lineNumber = e.__traceback__.tb_lineno
            raise Exception(f"CourseTopicScraper:scrapeCourse: {lineNumber}: {e}")
        

    def restartBrowser(self):
        try:
            asyncio.get_event_loop().run_until_complete(self.browserUtils.shutdownChromeViaWebsocket())
        except Exception as e:
            self.logger.warning(f"Could not shut down the browser cleanly: {e}")
        self.browser = self.browserUtils.loadBrowser()
        self.apiUtils.browser = self.browser
        self.loginUtils.browser = self.browser
        self.browser.set_window_size(1920, 1080)


    def scrapeCloudLabOrProject(self, textFileUrl):
        try:
            self.browser.get(textFileUrl)
            self.osUtils.sleep(5)
            self.seleniumBasicUtils.browser = self.browser
            self.seleniumBasicUtils.clickStartCloudlabsOrProject()
            self.seleniumBasicUtils.clickEndLabForCloudlabs()
            
            self.logger.info("Finding Sidebar topics")
            sideBarTopicsSelector = self.selectors["sideBarTopics"][f'{self.configJson["moduleType"]}']
            sideBarTopicsJsScript = f"""return document.querySelectorAll("{sideBarTopicsSelector}");"""
            sideBarTopics = self.browser.execute_script(sideBarTopicsJsScript)
            
            highlightedTopicProp = self.selectors["highlightedTopic"][f'{self.configJson["moduleType"]}']
            self.progressQueue.put(("max-topic", len(sideBarTopics)))
            for highlightedTopicIdx in range(len(sideBarTopics)):
                self.progressQueue.put(("progress-topic", highlightedTopicIdx+1))
                sideBarTopics = self.browser.execute_script(sideBarTopicsJsScript)
                highlightedTopicJsScript = f"""return arguments[0].getAttribute("class").search("{highlightedTopicProp}") !== -1"""
                highlightedTopic = self.browser.execute_script(highlightedTopicJsScript, sideBarTopics[highlightedTopicIdx])

                if highlightedTopic:
                    courseHeaderSelector = self.selectors["courseHeader"][f'{self.configJson["moduleType"]}']
                    courseHeaderJsScript = f"""return document.querySelectorAll("{courseHeaderSelector}")[0].innerText;"""
                    courseName = self.browser.execute_script(courseHeaderJsScript)
                    folderNameSlugified = self.fileUtils.filenameSlugify(courseName)
                    currentPath = os.path.join(self.outputFolderPath, folderNameSlugified)

                    topicHeaderSelector = self.selectors["topicHeader"][f'{self.configJson["moduleType"]}']
                    topicHeaderJsScript = f"""return document.querySelectorAll("{topicHeaderSelector}")[0].innerText;"""
                    topicName = self.browser.execute_script(topicHeaderJsScript)
                    filenameSlugified = self.fileUtils.filenameSlugify(topicName)
                    topicName = f"{highlightedTopicIdx:03}-{filenameSlugified}"
                    self.logger.info(f"Scraping topic: {courseName}/{topicName}")

                    topicUrl = self.browser.current_url
                    self.logger.info(f"""----------------------------------------------------------------------------------
                                    Scraping Topic: {topicName}: {topicUrl}
                                    """)
                    extraArgs = {"removeVScodeProjectWindow" : True, "resizeHorizontalGlutter": True}
                    self.scrapeTopic(currentPath, topicName, None, topicUrl, extraArgs)

                    if highlightedTopicIdx + 1 < len(sideBarTopics):
                        clickNextTopicJSScript = f"""arguments[0].click()"""
                        sideBarTopics = self.browser.execute_script(sideBarTopicsJsScript)
                        self.browser.execute_script(clickNextTopicJSScript, sideBarTopics[highlightedTopicIdx + 1])
                        self.osUtils.sleep(10)
                    else:
                        break
        except Exception as e:
            lineNumber = e.__traceback__.tb_lineno
            raise Exception(f"CourseTopicScraper:scrapeCloudLabOrProject: {lineNumber}: {e}")


    def scrapeTopicManual(self):
        try:
            sideBarTopicsSelector = self.selectors["sideBarTopics"][f'{self.configJson["moduleType"]}']
            sideBarTopicsJsScript = f"""return document.querySelectorAll("{sideBarTopicsSelector}");"""
            sideBarTopics = self.browser.execute_script(sideBarTopicsJsScript)

            highlightedTopicProp = self.selectors["highlightedTopic"][f'{self.configJson["moduleType"]}']
            for highlightedTopicIdx in range(len(sideBarTopics)):
                sideBarTopics = self.browser.execute_script(sideBarTopicsJsScript)
                highlightedTopicJsScript = f"""return arguments[0].getAttribute("class").search("{highlightedTopicProp}") !== -1"""
                highlightedTopic = self.browser.execute_script(highlightedTopicJsScript, sideBarTopics[highlightedTopicIdx])

                if highlightedTopic:
                    courseHeaderSelector = self.selectors["courseHeader"][f'{self.configJson["moduleType"]}']
                    courseHeaderJsScript = f"""return document.querySelectorAll("{courseHeaderSelector}")[0].innerText;"""
                    courseName = self.browser.execute_script(courseHeaderJsScript)
                    folderNameSlugified = self.fileUtils.filenameSlugify(courseName)
                    currentPath = os.path.join(self.outputFolderPath, folderNameSlugified)

                    topicHeaderSelector = self.selectors["topicHeader"][f'{self.configJson["moduleType"]}']
                    topicHeaderJsScript = f"""return document.querySelectorAll("{topicHeaderSelector}")[0].innerText;"""

                    topicName = self.browser.execute_script(topicHeaderJsScript)
                    filenameSlugified = self.fileUtils.filenameSlugify(topicName)
                    topicName = f"{highlightedTopicIdx:03}-{filenameSlugified}"
                    topicUrl = self.browser.current_url
                    self.logger.info(f"""----------------------------------------------------------------------------------
                                    Scraping Topic: {topicName}: {topicUrl}
                                    """)
                    extraArgs = {"removeVScodeProjectWindow" : True, "resizeHorizontalGlutter": True}
                    self.scrapeTopic(currentPath, topicName, None, topicUrl, extraArgs)

                    if self.configJson["autonext"] and highlightedTopicIdx + 1 < len(sideBarTopics):
                        clickNextTopicJSScript = f"""arguments[0].click()"""
                        sideBarTopics = self.browser.execute_script(sideBarTopicsJsScript)
                        self.browser.execute_script(clickNextTopicJSScript, sideBarTopics[highlightedTopicIdx + 1])
                        self.osUtils.sleep(10)
                    else:
                        break

        except Exception as e:
            lineNumber = e.__traceback__.tb_lineno
            raise Exception(f"CourseTopicScraper:scrapeTopicManual: {lineNumber}: {e}")
        

    def scrapeTopic(self, coursePath, topicName, topicApiContentJson, topicUrl, extraArgs=dict()):
        try:
            self.seleniumBasicUtils.browser = self.browser
            self.removeUtils.browser = self.browser
            self.showUtils.browser = self.browser
            self.singleFileUtils.browser = self.browser
            self.screenshotUtils.browser = self.browser
            self.printFileUtils.browser = self.browser
            courseTopicPath = os.path.join(coursePath, topicName)
            topicFilePath = os.path.join(courseTopicPath, f"{topicName}.{self.configJson['fileType']}")
            self.fileUtils.createFolderIfNotExists(courseTopicPath)
            pageData = None
            retries = 1

            maxAttempts = 3
            while retries <= maxAttempts:
                self.logger.info(f"Trying to load webpage {retries} of {maxAttempts}")
                try:
                    '''Creates new tab and closes the older tab'''
                    originalWindow = self.browser.current_window_handle
                    self.browser.switch_to.new_window('tab')
                    newWindow = self.browser.current_window_handle
                    self.logger.info(f"{originalWindow} {newWindow}")

                    try:
                        self.browser.switch_to.window(originalWindow)
                        self.browser.close()
                    except Exception as closeError:
                        self.logger.warning(f"Could not close the previous tab: {closeError}")

                    self.browser.switch_to.window(newWindow)
                    # self.singleFileUtils.injectSingleFileViaCDP()
                    self.browser.get(topicUrl)
                except Exception:
                    self.logger.info("Page Loading Issue, pressing ESC to stop page load")
                    try:
                        self.browser.execute_script("window.stop();")
                    except Exception as stopError:
                        # The tab's renderer is frozen; the next attempt opens a fresh tab.
                        self.logger.warning(f"Page is not responding, retrying in a new tab: {stopError}")
                        retries += 1
                        continue
                try:
                    self.browser.set_window_size(1920, 1080)
                    if self.seleniumBasicUtils.waitWebdriverToLoadTopicPage():
                        break
                except Exception as waitError:
                    self.logger.warning(f"Page is not responding, retrying in a new tab: {waitError}")
                retries += 1
            if retries > maxAttempts:
                raise Exception("Exception Caused: due to captcha or page load issue")
            if "resizeHorizontalGlutter" in extraArgs and extraArgs["resizeHorizontalGlutter"]:
                self.seleniumBasicUtils.resizeHorizontalGlutter()
            if "removeVScodeProjectWindow" in extraArgs and extraArgs["removeVScodeProjectWindow"]:
                self.removeUtils.removeVScodeProjectWindow()
            self.seleniumBasicUtils.addNameAttributeInNextBackButton()
            self.browserUtils.scrollPage()
            self.removeUtils.removeDialogBoxIfVisible()
            self.removeUtils.removeBlurWithCSS()
            self.removeUtils.removeMarkAsCompleted()
            self.removeUtils.removeUnwantedElements()
            self.showUtils.showSingleMarkDownQuizSolution()
            self.showUtils.showCodeSolutions()
            self.showUtils.showHints()
            self.showUtils.showHintsV2()
            self.showUtils.showSlides()
            self.showUtils.showCollapsedSections()
            self.browserUtils.setWindowSize()
            self.browserUtils.scrollPage()

            if self.configJson["scrapingMethod"] == "SingleFile-HTML":
                if self.configJson["fileType"] == "html":
                    self.singleFileUtils.fixAllObjectTags()
                    self.singleFileUtils.makeCodeSelectable()
                    if not self.configJson["useExtension"]:
                        self.singleFileUtils.injectSingleFileScriptsV1()
                        pageData = self.singleFileUtils.getSingleFileHtmlV1()
                    if self.configJson["useExtension"]:
                        pageData = self.singleFileUtils.getSingleFileHtmlV2()
                elif self.configJson["fileType"] == "html2pdf":
                    pageData = self.printFileUtils.printPdfAsCdp(topicName)
            if not pageData:
                pageData = self.screenshotUtils.getFullPageScreenshot(topicName)
                if "html" in self.configJson["fileType"]:
                    pageData = self.fileUtils.getHtmlWithImage(pageData, topicName)

            if self.configJson["fileType"] == "html":
                self.fileUtils.createTopicHtml(topicFilePath, pageData)
            elif self.configJson["fileType"] == "png":
                self.fileUtils.createPngFile(topicFilePath, pageData)
            elif self.configJson["fileType"] == "png2pdf":
                self.fileUtils.createPng2PdfFile(topicFilePath, pageData)
            elif self.configJson["fileType"] == "html2pdf":
                self.fileUtils.createHtml2PdfFile(topicFilePath, pageData)
            self.logger.info("Topic File Successfully Created")

            if topicApiContentJson:
                self.logger.debug(f"Course API Content JSON: {topicApiContentJson}")
                self.logger.info(f"Downloading Code and Quiz Files if found...")
                quizComponentIndex = 0
                codeComponentIndex = 0
                codeTypes = ["CodeTest", "TabbedCode", "EditorCode", "Code", "WebpackBin", "RunJS", "Sandpack"]
                quizTypes = ["Quiz", "StructuredQuiz"]
                for componentIndex, component in enumerate(topicApiContentJson):
                    componentType = component["type"]
                    # The lesson page is already saved; a code/quiz file we can't parse shouldn't stop the run.
                    try:
                        if any(item in componentType for item in codeTypes) and "content" in component:
                            self.codeUtils.downloadCodeFiles(courseTopicPath, component, codeComponentIndex)
                            codeComponentIndex += 1
                        elif any(item in componentType for item in quizTypes) and "content" in component:
                            self.quizUtils.downloadQuizFiles(courseTopicPath, component, quizComponentIndex)
                            quizComponentIndex += 1
                    except Exception as componentError:
                        self.logger.warning(f"Skipped saving {componentType} file for {topicName}: {componentError}")
                self.logger.info(f"Code and Quiz Files Downloaded if found.")
        except Exception as e:
            lineNumber = e.__traceback__.tb_lineno
            raise Exception(f"CourseTopicScraperMain:scrapeTopic: {lineNumber}: {e}")
