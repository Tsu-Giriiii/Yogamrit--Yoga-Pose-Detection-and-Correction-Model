from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import precision_score, recall_score, f1_score, accuracy_score, classification_report
from matplotlib import pyplot as plt
from pathlib import Path
from sklearn import metrics
import numpy as np
import joblib
import os

if __name__ == "__main__":
    dataset = str(Path(__file__).resolve().parent / 'Data/data_v5.csv')
    model_dir = str(Path(__file__).resolve().parent / 'Model_rf')

    model_save = os.path.join(model_dir, 'random_forest_model_v1.pkl')
    
    if not os.path.exists(model_dir):
        os.makedirs(model_dir)
    
    x = np.loadtxt(dataset, delimiter=',', dtype='float32', usecols=list(range(1, (18 * 2) + 1)))
    y = np.loadtxt(dataset, delimiter=',', dtype='int32', usecols=0)

    x_train, x_test, y_train, y_test = train_test_split(x, y, test_size=0.3, random_state=42)

    # Initialize Random Forest classifier
    model = RandomForestClassifier(
        n_estimators=200,
        max_depth=10,
        min_samples_split=5,
        class_weight='balanced',
        random_state=42,
        n_jobs=-1
    )
    
    # Train model
    model.fit(x_train, y_train)
    
    # Save model
    joblib.dump(model, model_save)
    print("Model saved to:", model_save)

    # Evaluate on test set
    predicted = model.predict(x_test)
    
    # Calculate metrics
    precision = precision_score(y_test, predicted, average='weighted')
    recall = recall_score(y_test, predicted, average='weighted')
    f1 = f1_score(y_test, predicted, average='weighted')
    accuracy = accuracy_score(y_test, predicted)

    # Display metrics
    print("\nModel Performance Metrics:")
    print(f"Accuracy: {accuracy:.4f}")
    print(f"Precision: {precision:.4f}")
    print(f"Recall: {recall:.4f}")
    print(f"F1-Score: {f1:.4f}")
    print("\nClassification Report:")
    print(classification_report(y_test, predicted))

    # Plot and save confusion matrix
    confusion_matrix = metrics.confusion_matrix(y_test, predicted)
    cm_display = metrics.ConfusionMatrixDisplay(confusion_matrix)
    cm_display.plot()
    plt.savefig(str(Path(__file__).resolve().parent / 'Model/rf_confusion_matrix.png'))
    plt.close()

    # Feature importance plot
    importances = model.feature_importances_
    indices = np.argsort(importances)[-20:]  # Top 20 features
    plt.figure(figsize=(10, 6))
    plt.title('Feature Importances')
    plt.barh(range(len(indices)), importances[indices], align='center')
    plt.yticks(range(len(indices)), [f'Feature {i}' for i in indices])
    plt.xlabel('Relative Importance')
    plt.tight_layout()
    plt.savefig(str(Path(__file__).resolve().parent / 'Model/rf_feature_importance.png'))
