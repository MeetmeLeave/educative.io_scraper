import os
from src.Utility.FileUtility import FileUtility
import json

class TOCUtility:
    @staticmethod
    def serializeTocAndStore(courseTitle: str, courseUrl: str, courseBasePath: str, toc: list, topicUrlsList: list, mergeExisting: bool = False):

        def generateTopic(topicIndex, topicName, topicApiUrl, topicUrl):
            filenameSlugified = fileUtils.filenameSlugify(topicName)
            formatTopicName = f"{topicIndex:03}-{filenameSlugified}"
            return (topicName, formatTopicName, topicApiUrl, topicUrl)
        
        fileUtils = FileUtility()
        tocFinal = []
        topicIdx = 0
        def topicFields(topic):
            # Topics come as dicts {"index", "title", "api_url", ...}; older code used (index, title, api_url) tuples.
            if isinstance(topic, dict):
                return topic["index"], topic["title"], topic["api_url"]
            return topic[0], topic[1], topic[2]

        for item in toc:
            if isinstance(item, dict) and "category" in item: # level 1 is a category
                category = {"category": item["category"], "topics": []}
                tocFinal.append(category)
                for top in item["topics"]:
                    category["topics"].append(generateTopic(*topicFields(top), topicUrlsList[topicIdx]))
                    topicIdx += 1
            else: # level 1 is a topic
                tocFinal.append(generateTopic(*topicFields(item), topicUrlsList[topicIdx]))
                topicIdx += 1
        tocPath = os.path.join(courseBasePath, "__toc__.json")
        if mergeExisting and os.path.isfile(tocPath):
            tocFinal = TOCUtility.mergeWithExisting(tocPath, tocFinal)
        resultJson = json.dumps({"course": courseTitle, "url": courseUrl, "toc": tocFinal}, indent= 4)
        fileUtils.createTextFile(tocPath, resultJson)

    @staticmethod
    def mergeWithExisting(tocPath, tocFinal):
        # Adds lessons from the existing TOC that the new one doesn't list (a run that started part-way through),
        # keeping categories in lesson-number order. Only used for category TOCs with numbered folder names.
        try:
            with open(tocPath) as f:
                existing = json.load(f).get("toc", [])
        except Exception:
            return tocFinal
        if not all(isinstance(c, dict) and "topics" in c for c in existing + tocFinal):
            return tocFinal
        number = lambda topic: int(str(topic[1]).split("-")[0])
        categories, seen = {}, set()
        for cat in tocFinal + existing:
            merged = categories.setdefault(cat["category"], [])
            for topic in cat["topics"]:
                topic = tuple(topic)
                if topic[1] not in seen:
                    seen.add(topic[1]); merged.append(topic)
        result = [{"category": name, "topics": sorted(topics, key=number)} for name, topics in categories.items() if topics]
        return sorted(result, key=lambda c: number(c["topics"][0]))