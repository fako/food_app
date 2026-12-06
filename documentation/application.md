Food App
========

The existing food apps are annoying:
* They have way too many features
* They try to gamify the experience with loud flashing screens
* It's buggy

With this repo the goal is to:
* Have a food+weight logging app that focusses mostly on that
* Uses LLM's to fill in possible data gaps (like food nutrition)
* Make it possible to make changes quickly when something is inconvenient or has a bug

Later in the development:
* Recipes should be ordered with online grocery stores

To do this we need a well thought through data model, that is as simple as possible, but allows some sophistication.
Where integrations happen we want a strategy pattern to make it easier to integrate other systems later as the world changes.


UI elements
-----------

Mobile first. A topbar. A menu icon left in that top bar that opens a menu. Right side has a "quick actions" button section that differs per screen.
More detailed form elements like a day selection calendar will popover from below.

The menu contains links to:
1) Diary
2) Weight
3) Foods
4) Recipes

Diary
-----

Current day is displayed in short form in the topbar (today, yesterday, tomorrow, Mon 1st, Tue 22nd etc) and has < and > buttons to browse.
Clicking the day opens a calendar in topover focused on current month, where you can switch the year, month and day more drastically.

In the quick actions is an i icon that opens remaining budgets. Budgets are bars for: caleries, carbs, fat and protein.
Where calories is full width and the rest much smaller on there own row next to each other.
The calories bar shows how much is used, what the goal is and how much is left also with a progress bar.
The smaller bars show what's left and what is the goal without a bar.

The main area shows the calories bar at the top.
Below that is a section with 4 accordions:
- Breakfast
- Lunch
- Dinner
- Snacks

Each accordion has a header showing the title of the section. There is a + icon that allows for adding a FoodLog.
Next to it is an icon showing middle aligned "...". It opens a small dropdown with the following options:
- copy to (opens a dropover where a day can get selected)
- add recipe (opens a dropover with a search bar where people can find "recipes", see below)
- clear (opens a dropover that user will delete all logs for this section with easy cancel options)

A FoodLog consists roughly of: 

```

class FoodItem(models.Model):
    owner: User  # foods are private: only the owner sees them
    title: str
    slug: str  # unique per owner
    calories: float  # calories per gram
    carbs: float  # per gram
    fat: float  # per gram
    protein: float  # per gram
    default_quantity: float = 100  # grams filled in when logging the food or adding it to a recipe
    shop: Shop | None  # always None for now
    created_at: datetime
    updated_at: datetime

class FoodLog(models.Model):
    day: date
    section: SectionEnum  # breakfast, snacks etc.
    grams: int = Field(default=100)
    food_item: FoodItem
```

In the interface when adding a FoodLog a dropover opens with a search bar, trying to find the FoodItem by title.
Once found the FoodLog for that FoodItem is added to the accordion where "grams" of the log can be adjusted by clicking the number on the right.
Swiping an item to the right will delete that item after a confirmation.


Weight
------

This screen shows a graph of all WeightLog. With in the quick actions bar a + to add such a log, through the popover
Directly below the graph is a non-editable list of the last 10 WeightLog, showing the day and entered weight in kg.

```
class WeightLog(models.Model):
    day: date
    weight: float  # precision of 1 decimal
```

In the quick actions button there is also a calendar icon. It opens a dropdown with following options:
- 7 days
- 30 days
- 60 days
- 90 days
- 6 months
- 1 year

The graph always ends on today and shows the history. If there is no history it extrapolates the last known weight to the end of the period.
The x-axis is somewhat dynamic and takes daily points for daily graphs or weekly averages for longer periods.
If a day is missing or entire week data in the log it is extrapolated to have remained the same.

Foods
-----

This is a catalog of the user's own FoodItems: every user has their own foods, nobody shares them. It has a + at the top of the main page. The plus will open an empty form where people can add an item. The main area has a search bar with FoodItem results directly below it. 

You can inspect and edit the FoodItem on a detail page by clicking a result. The back button on a detail page in the quickactions brings you back to the search page.

Recipes
-------

Very similar search interface as "Foods", but it manages "Recipe" as defined below:

```
class Recipe(models.Model):
    owner: User  # recipes are private, their ingredients are foods of the same owner
    title: str
    instructions: str
    slug: str
    shop: Shop | None  # always None for now
    created_at: datetime
    updated_at: datetime
    ingredients: dict[FoodItem: float]  # float are the grams and "FoodItem" can be id, but want to illustrate here
```

When on the detail page, the ingredients are similarly edited as the sections in Diary. It's an accordion like component,
but in this case always open, where grams are on the right and editable by clicking those numbers.

When a recipe gets added to a Diary section the accordion of that section ends with a button that opens the recipe on its detail page.
Only one recipe can be edited to a meal at a time. Clearing a section will also clear the recipe. People can add or delete FoodLogs still,
even if they are part of the recipe, this does not update the recipe only the logs (a Recipe copies FoodLogs into a section based on its ingredients).

Colors
------

Mainly greens and white, with yellow and or orange as eye catchers.
