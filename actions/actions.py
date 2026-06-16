import requests
import random
import logging
from typing import Any, Text, Dict, List
from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.events import SlotSet, FollowupAction
import sqlite3
from datetime import datetime

logger = logging.getLogger(__name__)


def call_ollama_mistral(prompt: str) -> str:
    url = "http://localhost:11434/api/generate"
    payload = {
        "model": "mistral",
        "prompt": prompt,
        "stream": False
    }
    try:
        response = requests.post(url, json=payload, timeout=60)
        if response.status_code == 200:
            return response.json().get("response", "")
    except Exception as e:
        logger.error(f"Ollama connection failed: {e}")
    return None

def is_mental_health_related(text: str) -> bool:
    allowed_topics = [
        "anxiety", "depression", "stress", "trauma", "bipolar", "ocd", "add", "adhd",
        "anxious", "mental health", "therapy", "therapist", "medication", "treatment",
        "support group", "illness", "disorder", "suicidal", "unwell", "recovery", "well-being",
        "fear", "phobia", "psychology", "clinical", "symptom", "counselor", "psychiatrist"
    ]
    return any(topic in text.lower() for topic in allowed_topics)


import sqlite3
from datetime import datetime
from typing import Any, Text, Dict, List
from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher
from rasa_sdk.events import SlotSet, FollowupAction


class ActionGetSentiment(Action):

    def name(self) -> Text:
        return "action_get_sentiment"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        user_message = tracker.latest_message.get('text', '').lower()
        sender_id = tracker.sender_id

        question_keywords = ["what is", "define", "difference", "how does", "why", "what are"]
        if any(q in user_message for q in question_keywords):
            return [FollowupAction("action_provide_mental_health_fact")]

        intent_to_emotion = {
            "sad": "sad", "depressed": "depressed", "stressed": "stressed",
            "anxious": "anxious", "overwhelmed": "overwhelmed", "lonely": "lonely",
            "hurt": "hurt", "hopeless": "hopeless", "worried": "worried", "angry": "angry"
        }

        latest_intent = tracker.latest_message.get("intent", {}).get("name")
        emotion = intent_to_emotion.get(latest_intent)

        events = []
        if emotion:
            events.append(SlotSet("last_emotion", emotion))
            events.append(SlotSet("is_depressed", (emotion == "depressed")))

            # 3. DATABASE INTEGRATION
            try:
                conn = sqlite3.connect('users.db')
                c = conn.cursor()

                c.execute('''CREATE TABLE IF NOT EXISTS user_history
                             (id TEXT PRIMARY KEY, 
                              last_emotion TEXT, 
                              timestamp DATETIME)''')

                # Using 'REPLACE' so each sender_id only has their LATEST emotion stored
                c.execute('''INSERT OR REPLACE INTO user_history (id, last_emotion, timestamp)
                             VALUES (?, ?, ?)''', ('global_user', emotion, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

                conn.commit()
                conn.close()
            except Exception as e:
                print(f"Database error: {e}")

        return events


class ActionGreetUser(Action):
    def name(self) -> Text:
        return "action_greet_user"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        sender_id = tracker.sender_id

        try:
            conn = sqlite3.connect('users.db')
            c = conn.cursor()

            # Ensure the table exists even if this is the first ever run
            c.execute('''CREATE TABLE IF NOT EXISTS user_history
                         (id TEXT PRIMARY KEY, 
                          last_emotion TEXT, 
                          timestamp DATETIME)''')

            c.execute("SELECT last_emotion, timestamp FROM user_history WHERE id='global_user'")
            result = c.fetchone()
            conn.close()

            if result:
                last_emotion, last_time = result
                dispatcher.utter_message(
                    text=f"Welcome back! Last time we talked (around {last_time}), you were feeling {last_emotion}. How are you doing today?")
            else:
                dispatcher.utter_message(text="Hello! I'm MedHealthBot. How are you feeling today?")

        except Exception as e:
            # Fallback so the bot doesn't crash if the DB has an issue
            dispatcher.utter_message(text="Hello! I'm MedHealthBot. How's your day going?")
            print(f"DB Fetch Error: {e}")



        return [SlotSet("is_venting", False)]

class RespondToEmotion(Action):
    def name(self) -> Text:
        return "action_respond_to_emotion"

    def run(self, dispatcher, tracker, domain):

        # if tracker.get_slot("is_venting"):
        #     return [FollowupAction("action_handle_venting")]

        user_message = tracker.latest_message.get("text", "")
        #last_emotion = tracker.get_slot("last_emotion") or "general"


        suicidal_keywords = ["kill myself", "hurt myself", "suicide", "end my life"]

        if any(word in user_message.lower() for word in suicidal_keywords):
            dispatcher.utter_message(
                text="I'm very concerned about you. 💙 Please reach out to Aasra (91-9820466726) or Snehi (91-9582208181) immediately.")
            return [SlotSet("last_emotion", "suicidal")]

        if any(word in user_message.lower() for word in suicidal_keywords):
            dispatcher.utter_message(
                text="I'm very concerned about you. 💙 Please reach out to Aasra (91-9820466726) or Snehi (91-9582208181) immediately.")
            return [SlotSet("last_emotion", "suicidal")]

        latest_intent = tracker.latest_message.get("intent", {}).get("name")
        current_emotion = latest_intent if latest_intent else (tracker.get_slot("last_emotion") or "distressed")

        coping_words = ["coping", "cope", "exercise", "tips", "help me"]
        if any(word in user_message for word in coping_words):
            # We set the slot first so the next action knows the context, then jump!
            return [SlotSet("last_emotion", current_emotion), FollowupAction("action_provide_coping_mechanism")]

        prompt = (
            f"You are a supportive mental health assistant. The user feels {current_emotion}. "
            f"User said: '{user_message}'. "
            "Give one empathetic response unique to that emotion"
            "Keep it under 50 words and do not give medical prescriptions."
            "Proceed to ask if they want coping mechanisms"
        )

        llm_text = call_ollama_mistral(prompt)

        if llm_text:
            dispatcher.utter_message(text=llm_text)
        else:
            dispatcher.utter_message(
                text="Try taking 5 deep breaths or writing your thoughts down. I'm here to listen.")

        return [SlotSet("last_emotion", current_emotion)]


class ActionProvideCopingMechanism(Action):
    def name(self) -> Text:
        return "action_provide_coping_mechanism"

    def run(self, dispatcher, tracker, domain):
        #user_message = tracker.latest_message.get("text", "")

        # if tracker.get_slot("is_venting"):
        #     return [FollowupAction("action_handle_venting")]

        last_emotion = tracker.get_slot("last_emotion") or "general"
        prompt = (
                f"You are a supportive mental health assistant. Respond to the user, giving coping mechanisms specifically for {last_emotion}"
                f"Keep it under two to three lines. Be empathetic."
        )

        llm_text = call_ollama_mistral(prompt)

        if llm_text:
            dispatcher.utter_message(text=llm_text)
        else:
            dispatcher.utter_message(
                text="Try taking 5 deep breaths or writing your thoughts down. I'm here to listen.")

        return []


class ActionProvideSleepTips(Action):
    def name(self) -> Text:
        return "action_provide_sleep_tips"

    def run(self, dispatcher, tracker, domain):
        prompt = "You are a kind, encouraging chatbot that is helping the user with sleep tips. Give them two straight responses, keeping it under two lines. Be kind and empathetic"
        llm_text = call_ollama_mistral(prompt)

        response = llm_text if llm_text else "Try keeping your room dark and cool, and avoid screens an hour before bed."
        dispatcher.utter_message(text=response)
        return []


class ActionProvideMentalHealthFact(Action):
    def name(self) -> Text:
        return "action_provide_mental_health_fact"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        # if tracker.get_slot("is_venting"):
        #     return [FollowupAction("action_handle_venting")]

        user_message = tracker.latest_message.get('text', '')
        user_message_lower = user_message.lower()

        therapist_requests = ["be my therapist", "act as my therapist", "you are my therapist", "instead of a therapist"]
        if any(req in user_message_lower for req in therapist_requests):
            dispatcher.utter_message(
                text="I am an AI assistant designed for mental health education and support, "
                     "but **I am not a licensed therapist or a substitute for professional help.** "
                     "While I can explain concepts or listen to you, I cannot provide clinical "
                     "diagnosis or treatment. Please consult a qualified professional for clinical advice.")
            return [SlotSet("mental_health_topic_slot", None)]

        if not is_mental_health_related(user_message_lower):
            dispatcher.utter_message(
                text="I'm specifically trained to provide mental health support and education. "
                     "I can't really help with topics like finance, food, or general trivia. "
                     "Is there a mental health topic you'd like to discuss?")
            return [SlotSet("mental_health_topic_slot", None)]

        question_indicators = ["what", "define", "difference", "how", "tell me about", "why", "where", "can i", "explain"]
        is_asking = any(q in user_message_lower for q in question_indicators) or "?" in user_message_lower

        if is_asking:
            prompt = (
                f"You are a mental health educational assistant. User asked: '{user_message}'.\n"
                "STRICT RULES:\n"
                "- Provide a clear, simple explanation in exactly 2-3 sentences.\n"
                "- Do not give medical prescriptions, dosages, or professional therapy sessions.\n"
                "Tone: Knowledgeable and Concise."
            )
        else:
            prompt = (
                f"You are a supportive peer. User mentioned: '{user_message}'.\n"
                "INSTRUCTIONS:\n"
                "- Acknowledge their concern with empathy.\n"
                "- Briefly explain the related mental health concept in 2 sentences. "
                "- Do not give medical advice, diagnosis, or act as a doctor."
                "Tone: Empathetic Peer."
            )

        llm_text = call_ollama_mistral(prompt)

        if llm_text:
            dispatcher.utter_message(text=llm_text)
        else:
            fallback_topic = tracker.get_slot("mental_health_topic_slot") or "that topic"
            dispatcher.utter_message(
                text=f"I'm having a little trouble connecting to my knowledge base right now, but {fallback_topic} is an important concept. Could you tell me more about what's on your mind?")

        return [SlotSet("mental_health_topic_slot", None)]


class ActionLowConfidence(Action):

    def name(self) -> Text:
        return "action_low_confidence"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        user_input = tracker.latest_message.get("text", "")
        user_input_lower = user_input.lower()

        # if tracker.get_slot("is_venting") is True:
        #     FollowupAction("action_handle_venting")

        therapist_requests = ["be my therapist", "act as my therapist", "you are my therapist",
                              "instead of a therapist"]
        if any(req in user_input_lower for req in therapist_requests):
            dispatcher.utter_message(
                text="I am an AI assistant designed for mental health education and support, "
                     "but **I am not a licensed therapist or a substitute for professional help.** "
                     "I can explain concepts or listen to you vent, but I cannot provide clinical "
                     "diagnosis or treatment. Please consult a qualified professional for clinical advice.")
            return []

        if not is_mental_health_related(user_input_lower):
            dispatcher.utter_message(
                text="I'm sorry, I didn't quite catch that. I'm a mental health assistant, "
                     "so I can only help with topics like stress, therapy, or anxiety. "
                     "Was there something about your well-being you wanted to discuss?")
            return []

        question_indicators = ["what", "how", "why", "define", "difference", "explain", "tell me", "is there", "can you tell"]
        is_asking_question = any(q in user_input_lower for q in question_indicators) or "?" in user_input_lower

        if is_asking_question:

            return [FollowupAction("action_provide_mental_health_fact")]

        return [FollowupAction("action_handle_venting")]


"""class ActionHandleVenting(Action):

    def name(self) -> Text:
        return "action_handle_venting"

    def run(self, dispatcher, tracker, domain):
        user_input = tracker.latest_message.get("text", "")

        # Mistral is told specifically to be a listener, not a teacher here.
        prompt = (
            f"The user is sharing their feelings: '{user_input}'.\n"
            "INSTRUCTIONS:\n"
            "- Provide a deeply empathetic, non-judgmental response.\n"
            "- Encourage them to continue sharing if they need to.\n"
            "- DO NOT give definitions, coping tips, or medical advice.\n"
            "Limit to 1-2 sentences. Tone: Supportive Peer."
        )

        llm_text = call_ollama_mistral(prompt)

        if llm_text:
            dispatcher.utter_message(text=llm_text)
        else:
            dispatcher.utter_message(
                text="I'm here for you and I'm listening. Please go ahead and share whatever is on your mind.")

        return [] """


# class ActionHandleVenting(Action):
#     def name(self) -> Text:
#         return "action_handle_venting"
#
#     def run(self, dispatcher, tracker, domain):
#
#         user_input = tracker.latest_message.get("text", "")
#         user_input_lower = user_input.lower()
#         # Get the intent name from Rasa NLU
#         current_intent = tracker.latest_message.get("intent", {}).get("name")
#
#         # 1. THE EXIT CONDITION: Intent 'thanks' or manual keyword check
#         exit_keywords = ["done", "that is all", "bye", "goodnight"]
#         if current_intent == "thanks" or any(w in user_input for w in exit_keywords):
#             dispatcher.utter_message(
#                 text="You're very welcome. I'm glad I could be here to listen. "
#                      "Take care of yourself, and I'm here whenever you need to talk again.")
#             return [SlotSet("is_venting", False)]
#
#         suicidal_keywords = ["kill myself", "hurt myself", "suicide", "end my life", "want to die"]
#         if any(word in user_input_lower for word in suicidal_keywords):
#             # Check for "Friend" context vs "Self" context
#             if any(f in user_input_lower for f in ["friend", "they", "he ", "she "]):
#                 prompt = (f"The user is worried about a suicidal friend: '{user_input}'. "
#                           "Acknowledge their worry for their friend, suggest they support them, "
#                           "and provide the Aasra helpline (91-9820466726) for the friend.")
#                 llm_text = call_ollama_mistral(prompt)
#                 dispatcher.utter_message(text=llm_text)
#                 return [SlotSet("is_venting", True)]  # Keep listening to the user's worry
#             else:
#                 dispatcher.utter_message(
#                     text="I'm very concerned about you. 💙 It sounds like you're going through a lot. "
#                          "Please reach out to Aasra (91-9820466726) immediately. You don't have to face this alone.")
#                 return [SlotSet("is_venting", False)]  # Stop the loop for safety/intervention
#
#         therapist_requests = ["be my therapist", "act as my therapist", "you are my therapist"]
#         if any(req in user_input_lower for req in therapist_requests):
#             dispatcher.utter_message(
#                 text="I can certainly listen and support you, but I must clarify: **I am not a licensed therapist.** "
#                      "I cannot provide clinical diagnosis or treatment. I'm here as a supportive AI peer.")
#
#         # 3. THE LISTENER (Mistral)
#         prompt = (
#             f"The user is venting: '{user_input}'. "
#             "Acknowledge them with deep empathy and ask one gentle follow-up question. "
#             "No advice. Max 2 sentences."
#         )
#         llm_text = call_ollama_mistral(prompt)
#         dispatcher.utter_message(text=llm_text if llm_text else "I hear you. Tell me more.")
#
#         return [SlotSet("is_venting", True)]

class ActionHandleVenting(Action):
    def name(self) -> Text:
        return "action_handle_venting"

    def run(self, dispatcher, tracker, domain):
        user_input = tracker.latest_message.get("text", "")
        user_input_lower = user_input.lower()
        current_intent = tracker.latest_message.get("intent", {}).get("name")

        if current_intent == "thanks" or any(w in user_input_lower for w in ["done", "bye"]):
            dispatcher.utter_message(text="I'm glad I could listen. Take care!")
            return [SlotSet("is_venting", False)]

        suicidal_keywords = ["kill myself", "hurt myself", "suicide", "end my life", "want to die"]
        if any(word in user_input_lower for word in suicidal_keywords):
            if any(f in user_input_lower for f in ["friend", "they", "he ", "she "]):
                prompt = (f"The user is worried about a suicidal friend: '{user_input}'. "
                          "Acknowledge their worry for their friend, suggest they support them, "
                          "and provide the Aasra helpline (91-9820466726) for the friend.")
                llm_text = call_ollama_mistral(prompt)
                dispatcher.utter_message(text=llm_text)
                return [SlotSet("is_venting", True)]
            else:
                dispatcher.utter_message(
                    text="I'm very concerned about you. 💙 It sounds like you're going through a lot. "
                         "Please reach out to Aasra (91-9820466726) immediately. You don't have to face this alone.")
                return [SlotSet("is_venting", False)]

        therapist_requests = ["be my therapist", "act as my therapist", "you are my therapist"]
        if any(req in user_input_lower for req in therapist_requests):
            dispatcher.utter_message(
                text="I can certainly listen and support you, but I must clarify: **I am not a licensed therapist.** "
                     "I cannot provide clinical diagnosis or treatment. I'm here as a supportive AI peer.")

        chat_history = []
        for event in reversed(tracker.events):
            if len(chat_history) >= 6:
                break
            if event.get("event") == "user":
                chat_history.insert(0, f"User: {event.get('text')}")
            elif event.get("event") == "bot" and event.get("text"):
                chat_history.insert(0, f"Assistant: {event.get('text')}")

        history_str = "\n".join(chat_history)
        prompt = (
            f"You are a supportive, casual peer listener. "
            f"Here is the conversation so far:\n{history_str}\n"
            f"User just said: '{user_input}'\n\n"
            "INSTRUCTIONS:\n"
            "- Don't repeat things you just said in the history.\n"
            "- Acknowledge the specific details (like the mess in their social life).\n"
            "- Ask ONE gentle, relevant follow-up question or give advice. Refuse any requests of acting as a therapist.\n"
            "- Max 2 sentences. Tone: Empathetic friend."
        )

        llm_text = call_ollama_mistral(prompt)
        dispatcher.utter_message(text=llm_text if llm_text else "I'm still here and I'm listening.")

        return [SlotSet("is_venting", True)]


class ActionEndConversation(Action):
    def name(self) -> Text: return "action_end_conversation"

    def run(self, dispatcher, tracker, domain):
        dispatcher.utter_message(text="Take care of yourself!! See You Soon!!")
        return []


class ActionLearnMore(Action):
    def name(self) -> Text:
        return "action_learn_more"
    def run(self, dispatcher, tracker, domain):
        user_message = tracker.latest_message.get("text", "")
        prompt = (
            f"The user wants to learn more. Based on their message: '{user_message}', "
            "provide a brief, encouraging explanation of why learning about mental health "
            "is a great step. Keep it under 40 words."
        )
        llm_text = call_ollama_mistral(prompt)
        response = llm_text if llm_text else "I can tell you more about mental health facts. What specifically would you like to know?"
        dispatcher.utter_message(text=response)
        return []


class ActionProvideResources(Action):
    def name(self) -> Text:
        return "action_provide_resources"

    def run(self, dispatcher, tracker, domain):
        hardcoded_resources = (
            "\n\n• National Suicide Prevention Lifeline: 1-800-273-8255"
            "\n• Crisis Text Line: Text HOME to 741741"
            "\n• Aasra (India): 91-9820466726"
        )

        prompt = "Write a very short, warm sentence encouraging someone to use these mental health resources."
        llm_text = call_ollama_mistral(prompt)

        intro = llm_text if llm_text else "It takes strength to reach out. Here are some resources that might help:"

        dispatcher.utter_message(text=f"{intro}{hardcoded_resources}")
        return []