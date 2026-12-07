from src.config import BASE_DATA_PATH, TARGET_COLUMN
from src.data_loader import load_csv
from src.data_preprocessing import split_and_stratify_data
from src.data_profiler import print_basic_stats, print_target_distribution
from src.train import train_and_register


def main():
    # 1. Load dataset
    df = load_csv(BASE_DATA_PATH)

    # 2. Print basic stats
    print_basic_stats(df)
    print_target_distribution(df, target_col=TARGET_COLUMN)

    # 3. Split into train and test sets
    X_train, X_test, y_train, y_test = split_and_stratify_data(
        df, target_col=TARGET_COLUMN
    )

    # 4. Train, evaluate, and upload model to MLflow as @production
    model_uri = train_and_register(X_train, X_test, y_train, y_test)
    print(f"Model registered successfully: {model_uri}")


if __name__ == "__main__":
    main()