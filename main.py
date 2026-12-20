"""Desktop entry point for Thought Book."""

from note_app import main

if __name__ == "__main__":
    try:
        import os
        from dotenv import load_dotenv

        load_dotenv()

        env = os.getenv("ENV", "prod")
        if env == "prod":
            print(f"ENV = {env}")
            main()

    except Exception as e:
        print(e)
    finally:
        main()
    
