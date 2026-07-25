import { BrowserRouter, Routes, Route } from 'react-router-dom'
import DeckListView from './components/DeckListView'
import DeckEditorView from './components/DeckEditorView'
import './App.css'

export default function App() {
  return (
    <BrowserRouter>
      <div className="app">
        <Routes>
          <Route path="/" element={<DeckListView />} />
          <Route path="/decks/:name" element={<DeckEditorView />} />
        </Routes>
      </div>
    </BrowserRouter>
  )
}
