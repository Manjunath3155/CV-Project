import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()


class RecipeGenerator:
    def __init__(self):
        self.api_key = os.getenv("GEMINI_API_KEY")
        self.client = genai.Client(api_key=self.api_key)
        self.model = "gemini-2.0-flash"

    def generate_recipes_from_ingredients(self, image_data_list=None, text_ingredients=None, mime_types=None):
        """
        Generate top 5 recipes from ingredient images and/or text input
        """
        # Don't catch exceptions here, let them bubble up to app.py
        if not image_data_list and not text_ingredients:
            print("No ingredients provided")
            # Return empty list or specific error instead of fallback
            return []

        # Determine input type for logging
        if image_data_list and text_ingredients:
            print(f"Generating recipes from {len(image_data_list)} images + text ingredients: '{text_ingredients}'")
        elif image_data_list:
            print(f"Generating recipes from {len(image_data_list)} ingredient images")
        else:
            print(f"Generating recipes from text ingredients: '{text_ingredients}'")

        # Create the prompt for recipe generation
        prompt_intro = ""
        if image_data_list and text_ingredients:
            prompt_intro = """Analyze these ingredient images AND the following text list of ingredients.
STRICT REQUIREMENT: You must Suggest the TOP 5 RECIPES that specifically use these provided ingredients. 
Do NOT suggest random recipes. Focus on what is available.

Text ingredients provided:
{text_ingredients}

Combined with the ingredient images shown."""
        elif image_data_list:
            prompt_intro = """Analyze these ingredient images and suggest the TOP 5 RECIPES that can be made using these specific ingredients.
STRICT REQUIREMENT: Use the ingredients visible in the images. Do NOT suggest unrelated random recipes."""
        else:
            prompt_intro = """Based on the following ingredients, suggest the TOP 5 RECIPES that can be made using them.
STRICT REQUIREMENT: Use these ingredients as the main components.

Ingredients:
{text_ingredients}"""

        # Format prompt with text ingredients if provided
        if text_ingredients and '{text_ingredients}' in prompt_intro:
            prompt_intro = prompt_intro.format(text_ingredients=text_ingredients)
        
        prompt = prompt_intro + """

For each recipe, provide:
1. Recipe Name: [creative, appealing name]
2. Short Description: [one sentence describing the dish - max 15 words]
3. Prep Time: [estimated time]
4. Difficulty: [Easy/Medium/Hard]
5. Cuisine Type: [e.g., Italian, Asian, American, etc.]
6. Detailed Instructions: [step-by-step cooking instructions, 5-8 steps]
7. Additional Ingredients Needed: [list any common pantry items needed]
8. Nutritional Highlights: [brief nutritional benefits]

Format your response EXACTLY as follows for each recipe:

---RECIPE 1---
NAME: [Recipe Name]
SHORT_DESC: [One sentence description]
PREP_TIME: [time]
DIFFICULTY: [level]
CUISINE: [type]
ADDITIONAL_INGREDIENTS: [list]
NUTRITION: [highlights]
DETAILED_INSTRUCTIONS:
1. [Step 1]
2. [Step 2]
3. [Step 3]
...

---RECIPE 2---
[Same format]

Continue for all 5 recipes.

Be creative and suggest diverse recipes ranging from easy to moderate difficulty.
Focus on practical, delicious recipes that home cooks would love."""

        # Create parts for text and images
        parts = [types.Part(text=prompt)]
        
        # Add all ingredient images if provided
        if image_data_list:
            for idx, image_data in enumerate(image_data_list):
                print(f"Adding ingredient image {idx + 1}...")
                
                # Use provided mime type or default to jpeg
                mime_type = "image/jpeg"
                if mime_types and idx < len(mime_types):
                    mime_type = mime_types[idx]
                    
                image_part = types.Part(
                    inline_data=types.Blob(
                        mime_type=mime_type,
                        data=image_data
                    )
                )
                parts.append(image_part)

        print("Sending to Gemini API...")
        response = self.client.models.generate_content(
            model=self.model,
            contents=parts,
            config=types.GenerateContentConfig(
                temperature=0.7,  # Higher temperature for more creative recipes
                max_output_tokens=3000,
            ),
        )

        gemini_response = response.text
        print("Received response from Gemini")

        # Parse the response to extract recipes
        recipes = self.parse_recipe_response(gemini_response)

        return recipes

    def parse_recipe_response(self, response_text):
        """
        Parse Gemini's response to extract structured recipe data
        """
        try:
            recipes = []
            recipe_blocks = response_text.split("---RECIPE")
            
            for block in recipe_blocks[1:]:  # Skip first empty split
                if not block.strip():
                    continue
                    
                recipe = {
                    "name": "",
                    "short_description": "",
                    "prep_time": "",
                    "difficulty": "",
                    "cuisine": "",
                    "additional_ingredients": "",
                    "nutrition": "",
                    "detailed_instructions": []
                }
                
                lines = block.strip().split("\n")
                current_section = None
                
                for line in lines:
                    line = line.strip()
                    if not line:
                        continue
                        
                    if line.startswith("NAME:"):
                        recipe["name"] = line.replace("NAME:", "").strip()
                    elif line.startswith("SHORT_DESC:"):
                        recipe["short_description"] = line.replace("SHORT_DESC:", "").strip()
                    elif line.startswith("PREP_TIME:"):
                        recipe["prep_time"] = line.replace("PREP_TIME:", "").strip()
                    elif line.startswith("DIFFICULTY:"):
                        recipe["difficulty"] = line.replace("DIFFICULTY:", "").strip()
                    elif line.startswith("CUISINE:"):
                        recipe["cuisine"] = line.replace("CUISINE:", "").strip()
                    elif line.startswith("ADDITIONAL_INGREDIENTS:"):
                        recipe["additional_ingredients"] = line.replace("ADDITIONAL_INGREDIENTS:", "").strip()
                    elif line.startswith("NUTRITION:"):
                        recipe["nutrition"] = line.replace("NUTRITION:", "").strip()
                    elif line.startswith("DETAILED_INSTRUCTIONS:"):
                        current_section = "instructions"
                    elif current_section == "instructions" and (line[0].isdigit() or line.startswith("-")):
                        # Remove numbering and add to instructions
                        instruction = line.lstrip("0123456789.-) ").strip()
                        if instruction:
                            recipe["detailed_instructions"].append(instruction)
                
                # Only add recipe if it has at least a name
                if recipe["name"]:
                    recipes.append(recipe)
                
                # Limit to 5 recipes
                if len(recipes) >= 5:
                    break
            
            # If we got less than 5 recipes, try alternate parsing
            if len(recipes) < 5:
                print(f"Warning: Only parsed {len(recipes)} recipes, expected 5")
            
            return recipes

        except Exception as e:
            # Re-raise the exception so app.py can handle it and send error to frontend
            print(f"Error in recipe generation: {e}")
            raise e

    def create_fallback_recipes(self):
        """
        Create fallback recipes when API fails
        """
        return [
            {
                "name": "Simple Veggie Stir-Fry",
                "short_description": "Quick and healthy vegetable stir-fry with basic seasonings",
                "prep_time": "15 minutes",
                "difficulty": "Easy",
                "cuisine": "Asian",
                "additional_ingredients": "Soy sauce, garlic, ginger, oil",
                "nutrition": "High in vitamins and fiber, low calorie",
                "detailed_instructions": [
                    "Heat oil in a large pan or wok over high heat",
                    "Add minced garlic and ginger, stir for 30 seconds",
                    "Add harder vegetables first (carrots, broccoli) and stir-fry for 3-4 minutes",
                    "Add softer vegetables and continue cooking for 2-3 minutes",
                    "Season with soy sauce, salt, and pepper to taste",
                    "Serve hot over rice or noodles"
                ]
            },
            {
                "name": "Fresh Garden Salad",
                "short_description": "Crisp and refreshing salad with available ingredients",
                "prep_time": "10 minutes",
                "difficulty": "Easy",
                "cuisine": "International",
                "additional_ingredients": "Olive oil, lemon juice, salt, pepper",
                "nutrition": "Rich in vitamins, minerals, and antioxidants",
                "detailed_instructions": [
                    "Wash and dry all vegetables thoroughly",
                    "Chop vegetables into bite-sized pieces",
                    "Place in a large bowl",
                    "Whisk together olive oil, lemon juice, salt, and pepper for dressing",
                    "Pour dressing over salad just before serving",
                    "Toss gently and serve immediately"
                ]
            },
            {
                "name": "Roasted Vegetable Medley",
                "short_description": "Oven-roasted vegetables with herbs and olive oil",
                "prep_time": "30 minutes",
                "difficulty": "Easy",
                "cuisine": "Mediterranean",
                "additional_ingredients": "Olive oil, herbs (rosemary, thyme), salt, pepper",
                "nutrition": "Caramelized flavors enhance natural sweetness and nutrients",
                "detailed_instructions": [
                    "Preheat oven to 425°F (220°C)",
                    "Cut vegetables into uniform pieces",
                    "Toss with olive oil, herbs, salt, and pepper",
                    "Spread in a single layer on baking sheet",
                    "Roast for 25-30 minutes, stirring halfway through",
                    "Vegetables should be tender and lightly browned",
                    "Serve warm as a side dish or over grains"
                ]
            },
            {
                "name": "Quick Veggie Soup",
                "short_description": "Comforting homemade soup with fresh vegetables",
                "prep_time": "25 minutes",
                "difficulty": "Easy",
                "cuisine": "International",
                "additional_ingredients": "Vegetable broth, onion, garlic, herbs",
                "nutrition": "Hydrating, warming, packed with vegetables",
                "detailed_instructions": [
                    "Sauté diced onions and garlic in a large pot until fragrant",
                    "Add chopped vegetables starting with hardest ones",
                    "Pour in vegetable broth to cover vegetables",
                    "Bring to a boil, then reduce heat and simmer",
                    "Cook until all vegetables are tender (15-20 minutes)",
                    "Season with salt, pepper, and herbs",
                    "Serve hot with crusty bread"
                ]
            },
            {
                "name": "Mixed Vegetable Fritters",
                "short_description": "Crispy pan-fried patties loaded with veggies",
                "prep_time": "20 minutes",
                "difficulty": "Medium",
                "cuisine": "Fusion",
                "additional_ingredients": "Flour, eggs, breadcrumbs, spices, oil for frying",
                "nutrition": "Good source of fiber and vegetables",
                "detailed_instructions": [
                    "Grate or finely chop all vegetables",
                    "Mix vegetables with flour, beaten eggs, and seasonings",
                    "Add breadcrumbs until mixture holds together",
                    "Form into small patties",
                    "Heat oil in a pan over medium heat",
                    "Fry patties until golden brown on both sides (3-4 minutes per side)",
                    "Drain on paper towels and serve with your favorite sauce"
                ]
            }
        ]
