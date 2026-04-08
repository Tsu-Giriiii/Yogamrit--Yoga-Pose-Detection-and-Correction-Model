import pandas as pd
import numpy as np
from sklearn import metrics
from sklearn.model_selection import train_test_split
from sklearn.metrics import precision_score, recall_score, f1_score, accuracy_score, classification_report
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset
import os
from pathlib import Path
import matplotlib.pyplot as plt

# PARAMETERS
INPUT_SIZE = 36
HIDDEN_SIZE = 16
NUM_CLASSES = 8
NUM_LAYERS = 1
SEQ_LENGTH = 1  # Set to 1 since we treat each row as a "sequence" of 1
BATCH_SIZE = 64
NUM_EPOCHS = 10
LEARNING_RATE = 0.001

# 1. Load and preprocess the data
df = pd.read_csv(r'Data\data_v9.csv')
model_dir = str(Path(__file__).resolve().parent / 'Model_lstm')

model_save = os.path.join(model_dir, 'model_v1.pth')

if not os.path.exists(model_dir):
        os.makedirs(model_dir)

# Extract X and y from the DataFrame
x = df.iloc[:, 1:].values.astype('float32')  # All columns except the first
y = df.iloc[:, 0].values.astype('int32')     # First column as target




# Reshape X for LSTM: (samples, sequence_length, input_size)
x = x.reshape(x.shape[0], SEQ_LENGTH, INPUT_SIZE)

# Split into training and testing
X_train, X_test, y_train, y_test = train_test_split(x, y, test_size=0.3, random_state=42)

# Convert to PyTorch tensors
X_train_tensor = torch.tensor(X_train, dtype=torch.float32)
y_train_tensor = torch.tensor(y_train, dtype=torch.long)
X_test_tensor = torch.tensor(X_test, dtype=torch.float32)
y_test_tensor = torch.tensor(y_test, dtype=torch.long)

train_dataset = TensorDataset(X_train_tensor, y_train_tensor)
test_dataset = TensorDataset(X_test_tensor, y_test_tensor)

train_loader = DataLoader(train_dataset, batch_size=BATCH_SIZE, shuffle=True)
test_loader = DataLoader(test_dataset, batch_size=BATCH_SIZE)


class LSTMClassifier(nn.Module):
    def __init__(self, input_size, hidden_size, num_classes, num_layers):
        super(LSTMClassifier, self).__init__()
        self.lstm = nn.LSTM(input_size, hidden_size, num_layers, batch_first=True)
        self.fc = nn.Linear(hidden_size, num_classes)

    def forward(self, x):
        # x shape: (batch, seq_len, input_size)
        out, _ = self.lstm(x)  # out: (batch, seq_len, hidden_size)
        out = out[:, -1, :]    # Take output of last time step
        out = self.fc(out)
        return out
    


# 3. Train the model
device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
model = LSTMClassifier(INPUT_SIZE, HIDDEN_SIZE, NUM_CLASSES, NUM_LAYERS).to(device)

criterion = nn.CrossEntropyLoss()
optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)

train_losses = []
test_losses = []
train_accuracies = []
test_accuracies = []

# Early stopping parameters
early_stopping_patience = 3
best_loss = float('inf')
patience_counter = 0

for epoch in range(NUM_EPOCHS):
    model.train()
    running_loss = 0.0
    correct_train = 0
    total_train = 0

    for X_batch, y_batch in train_loader:
        X_batch, y_batch = X_batch.to(device), y_batch.to(device)
        outputs = model(X_batch)
        loss = criterion(outputs, y_batch)

        optimizer.zero_grad()
        loss.backward()
        optimizer.step()

        running_loss += loss.item()
        _, predicted = torch.max(outputs.data, 1)
        total_train += y_batch.size(0)
        correct_train += (predicted == y_batch).sum().item()

    avg_train_loss = running_loss / len(train_loader)
    train_accuracy = correct_train / total_train

    # Evaluate on test data
    model.eval()
    with torch.no_grad():
        running_test_loss = 0.0
        correct_test = 0
        total_test = 0
        for X_batch, y_batch in test_loader:
            X_batch, y_batch = X_batch.to(device), y_batch.to(device)
            outputs = model(X_batch)
            loss = criterion(outputs, y_batch)
            running_test_loss += loss.item()

            _, predicted = torch.max(outputs.data, 1)
            total_test += y_batch.size(0)
            correct_test += (predicted == y_batch).sum().item()

    avg_test_loss = running_test_loss / len(test_loader)
    test_accuracy = correct_test / total_test

    # Store for plotting
    train_losses.append(avg_train_loss)
    test_losses.append(avg_test_loss)
    train_accuracies.append(train_accuracy)
    test_accuracies.append(test_accuracy)

    print(f"Epoch [{epoch+1}/{NUM_EPOCHS}] "
          f"Train Loss: {avg_train_loss:.4f}, Train Acc: {train_accuracy:.4f}, "
          f"Test Loss: {avg_test_loss:.4f}, Test Acc: {test_accuracy:.4f}")

    # Early stopping
    if avg_train_loss < best_loss:
        best_loss = avg_train_loss
        patience_counter = 0
        torch.save(model.state_dict(), model_save)
    else:
        patience_counter += 1
        if patience_counter >= early_stopping_patience:
            print(f"Early stopping triggered at epoch {epoch+1}")
            break



# 4. Evaluate the model
model.eval()


all_preds = []
all_labels = []

with torch.no_grad():
    for X_batch, y_batch in test_loader:
        X_batch, y_batch = X_batch.to(device), y_batch.to(device)
        outputs = model(X_batch)
        _, predicted = torch.max(outputs.data, 1)
        all_preds.extend(predicted.cpu().numpy())
        all_labels.extend(y_batch.cpu().numpy())

# Convert to numpy arrays
actual = np.array(all_labels)
predicted = np.array(all_preds)


accuracy = accuracy_score(actual, predicted)
print(f'Accuracy on test data: {accuracy:.2f}%')


# Calculate metrics
precision = precision_score(actual, predicted, average='weighted')
recall = recall_score(actual, predicted, average='weighted')
f1 = f1_score(actual, predicted, average='weighted')
accuracy = accuracy_score(actual, predicted)

# Display metrics
print("\nModel Performance Metrics:")
print(f"Accuracy: {accuracy:.4f}")
print(f"Precision: {precision:.4f}")
print(f"Recall: {recall:.4f}")
print(f"F1-Score: {f1:.4f}")
print("\nClassification Report:")
print(classification_report(actual, predicted))

confusion_matrix = metrics.confusion_matrix(actual, predicted)
cm_display = metrics.ConfusionMatrixDisplay(confusion_matrix)

cm_display.plot()
plt.savefig(str(Path(__file__).resolve().parent / 'Model/confusion_matrix.png'))

# Plotting Accuracy and Loss
fig, axs = plt.subplots(1, 2, figsize=(12, 5))

# Accuracy Plot
axs[0].plot(train_accuracies, label='Train Accuracy', marker='o')
axs[0].plot(test_accuracies, label='Test Accuracy', marker='x')
axs[0].set_title('Accuracy vs Epoch')
axs[0].set_xlabel('Epoch')
axs[0].set_ylabel('Accuracy')
axs[0].legend()
axs[0].grid(True)

# Loss Plot
axs[1].plot(train_losses, label='Train Loss', marker='o')
axs[1].plot(test_losses, label='Test Loss', marker='x')
axs[1].set_title('Loss vs Epoch')
axs[1].set_xlabel('Epoch')
axs[1].set_ylabel('Loss')
axs[1].legend()
axs[1].grid(True)

plt.tight_layout()
plt.show()
