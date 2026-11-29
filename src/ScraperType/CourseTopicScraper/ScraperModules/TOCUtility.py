import os
from src.Utility.FileUtility import FileUtility
import json

class TOCUtility:
    @staticmethod
    def serializeTocAndStore(courseTitle: str, courseUrl: str, courseBasePath: str, toc: list, topicUrlsList: list):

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
        resultJson = json.dumps({"course": courseTitle, "url": courseUrl, "toc": tocFinal}, indent= 4)
        fileUtils.createTextFile(os.path.join(courseBasePath, "__toc__.json"), resultJson)