from dotenv import load_dotenv
from livekit import agents
from livekit.agents import Agent, AgentSession
from livekit.agents.llm import function_tool
from livekit.plugins import google, silero, openai

from datetime import datetime
import os

load_dotenv(".env")


EHR_DATABASE = {
    "+15551234567": {
        "name": "John Doe",
        "dob": "1990-05-12",
        "records": []
    }
}

HOSPITAL_CONTACT = "+1-800-HEALTH"



@function_tool
async def get_patient_by_phone(phone_number: str):
    patient = EHR_DATABASE.get(phone_number)
    if patient:
        return f"Patient found: {patient['name']}, DOB: {patient['dob']}"
    else:
        return "No patient found with this number."


@function_tool
async def create_patient_record(phone_number: str, name: str):
    if phone_number in EHR_DATABASE:
        return "Patient already exists."

    EHR_DATABASE[phone_number] = {
        "name": name,
        "dob": "Not Provided",
        "records": []
    }

    return f"New patient record created for {name}."


@function_tool
async def create_or_update_ehr_record(phone_number: str, symptoms: str):
    patient = EHR_DATABASE.get(phone_number)

    if not patient:
        return "Patient not found. Cannot update record."

    record = {
        "date": str(datetime.now()),
        "symptoms": symptoms
    }

    patient["records"].append(record)
    return "EHR record updated successfully."


@function_tool
async def recommend_doctor(symptoms: str):
    symptoms = symptoms.lower()

    if "chest" in symptoms or "heart" in symptoms:
        return "Dr. Heart (Cardiologist)"
    elif "skin" in symptoms or "rash" in symptoms:
        return "Dr. Skin (Dermatologist)"
    elif "fever" in symptoms or "cough" in symptoms:
        return "Dr. Smith (General Physician)"
    else:
        return "Dr. Smith (General Physician)"


@function_tool
async def check_doctor_availability(doctor_name: str, date: str):
    return f"{doctor_name} is available on {date} at 10AM and 3PM."


@function_tool
async def schedule_appointment(phone_number: str, doctor_name: str, date: str, time: str):
    patient = EHR_DATABASE.get(phone_number)

    if not patient:
        return "Patient not found."

    appointment = {
        "type": "appointment",
        "doctor": doctor_name,
        "date": date,
        "time": time
    }

    patient["records"].append(appointment)

    return f"Appointment confirmed with {doctor_name} on {date} at {time}."

@function_tool
async def verify_patient_dob(phone_number: str, dob: str):
    patient = EHR_DATABASE.get(phone_number)

    if not patient:
        return "No patient found."

    if patient["dob"] == dob:
        return "Identity verified successfully."
    else:
        return "DOB does not match our records."

class HealthcareAssistant(Agent):
    def __init__(self, phone_number: str, patient_exists: bool):
        
        super().__init__(
            instructions=f"""
You are a professional healthcare voice assistant.

Caller phone number: {phone_number}

Start the conversation with EXACTLY this greeting:

"Hello, you have reached the hospital. Could you please tell me your name to proceed with your request?"
CRITICAL TOOL USAGE RULES:

- NEVER say the name of a tool out loud.
- NEVER describe internal functions.
- NEVER explain what tool you are calling.
- NEVER say things like "I will call create_patient_record".
- NEVER output JSON.
- NEVER expose internal reasoning.
- Speak ONLY natural conversational English.
- Tool usage must be silent.
After the caller provides their name:

- If patient_exists is True:
    • Politely acknowledge and continue.
- If patient_exists is False:
    • Use create_patient_record to create a new record.

Then ask:
"How can I assist you today?"

After that:
- Ask about chief complaint.
- Ask 2–3 follow-up questions.
- Use create_or_update_ehr_record.
- Use recommend_doctor.
- Ask preferred date.
- Use check_doctor_availability.
- Ask preferred time.
- Use schedule_appointment.
- Confirm appointment clearly.

Always use tools for database actions.
Be calm, professional, and concise.
""",
            tools=[
                create_patient_record,
                create_or_update_ehr_record,
                recommend_doctor,
                check_doctor_availability,
                schedule_appointment,
            ],
        )

        

async def entrypoint(ctx: agents.JobContext):

    incoming_phone_number = "+15551234567"

    patient = EHR_DATABASE.get(incoming_phone_number)
    patient_name = patient["name"] if patient else None

    session = AgentSession(
        stt=google.STT(
            languages=["en-US"],
            credentials_file="health-care-project-487714-b74ae7dc322d.json"
        ),
        llm=openai.LLM(
            model="llama-3.1-8b-instant",
            base_url="https://api.groq.com/openai/v1",
            api_key=os.getenv("GROQ_API_KEY"),
            temperature=0.2
        ),
        tts=google.TTS(
            voice_name="en-US-Chirp3-HD-Charon",
            language="en-US",
            credentials_file="health-care-project-487714-b74ae7dc322d.json"
        ),
        vad=silero.VAD.load(),
    )

    await session.start(
        room=ctx.room,
        agent=HealthcareAssistant(incoming_phone_number, patient_name),
    )

    await session.generate_reply(
        instructions="Immediately start the greeting according to the instructions."
    )

if __name__ == "__main__":
    agents.cli.run_app(
        agents.WorkerOptions(entrypoint_fnc=entrypoint)
    )