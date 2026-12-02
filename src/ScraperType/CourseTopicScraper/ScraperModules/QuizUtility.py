import os

from src.Logging.Logger import Logger
from src.Utility.FileUtility import FileUtility


class QuizUtility:
    def __init__(self, configJson):
        self.generatedText = None
        self.component = None
        self.quizFolderPath = None
        self.fileUtils = FileUtility()
        self.configJson = configJson
        self.logger = Logger(configJson, "QuizUtility").logger


    def downloadQuizFiles(self, courseTopicPath, component, componentIndex):
        try:
            self.component = component
            if "StructuredQuiz" in component["type"]:
                self.quizFolderPath = os.path.join(courseTopicPath, f"MarkDownQuiz")
                self.downloadMarkdownQuizFiles()
            elif "Quiz" in component["type"]:
                self.quizFolderPath = os.path.join(courseTopicPath, f"Quiz")
                self.downloadQuiz()

            self.fileUtils.createFolderIfNotExists(self.quizFolderPath)
            textFilePath = os.path.join(self.quizFolderPath, f"Quiz-{componentIndex + 1}.txt")
            self.fileUtils.createTextFile(textFilePath, self.generatedText)
            self.logger.info(f"Quiz Downloaded at: {textFilePath}")
        except Exception as e:
            lineNumber = e.__traceback__.tb_lineno
            raise Exception(f"QuizUtility:downloadQuizFiles: {lineNumber}: {e}")


    def downloadMarkdownQuizFiles(self):
        try:
            self.logger.info("Downloading MarkDown Quiz...")
            content = self.component["content"]
            questions = content["questions"]
            self.generatedText = ""
            for questionIndex, question in enumerate(questions):
                questionText = question["questionText"]
                answerText = question["answerText"]
                self.generatedText += f"""
## Question {questionIndex + 1}
{questionText}
### Answer
{answerText}
---------------------------------------
"""
        except Exception as e:
            lineNumber = e.__traceback__.tb_lineno
            raise Exception(f"QuizUtility:downloadMarkdownQuizFiles: {lineNumber}: {e}")


    def downloadQuiz(self):
        try:
            self.logger.info("Downloading Quiz...")
            content = self.component["content"]
            if "questions" in content:
                questions = content["questions"]
                self.generatedText = ""
                for questionIndex, question in enumerate(questions):
                    if "questionText" not in question:
                        self.generatedText += self.formatQuestionV2(questionIndex, question)
                        continue
                    questionText = question["questionText"]
                    questionOptions = question["questionOptions"]
                    questionOptionsText = ""
                    for optionIndex, option in enumerate(questionOptions):
                        optionText = option["text"]
                        explanation = ""
                        if option.get("explanation"):
                            explanation = option["explanation"].get("mdText") or ""
                        correct = "Correct" if "correct" in option and option["correct"] else "Incorrect"
                        questionOptionsText += f"""
{optionIndex + 1}. {optionText}
{correct}
{explanation}
----------------------------
"""
                    self.generatedText += f"""
## Question {questionIndex + 1}
{questionText}
### Options
{questionOptionsText}
---------------------------------------------
"""
        except Exception as e:
            lineNumber = e.__traceback__.tb_lineno
            raise Exception(f"QuizUtility:downloadQuiz: {lineNumber}: {e}")


    @staticmethod
    def formatQuestionV2(questionIndex, question):
        # QuizWidget (content version 2): prompt / options[{id, label}] / correctIds / explanation / hint
        correctIds = set(question.get("correctIds") or [])
        optionsText = ""
        for optionIndex, option in enumerate(question.get("options") or []):
            correct = "Correct" if option.get("id") in correctIds else "Incorrect"
            optionsText += f"""
{optionIndex + 1}. {option.get("label", "")}
{correct}
----------------------------
"""
        extra = ""
        if question.get("hint"):
            extra += f"### Hint\n{question['hint']}\n"
        if question.get("explanation"):
            extra += f"### Explanation\n{question['explanation']}\n"
        return f"""
## Question {questionIndex + 1}
{question.get("prompt", "")}
### Options
{optionsText}
{extra}---------------------------------------------
"""
